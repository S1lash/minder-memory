#!/usr/bin/env python3
"""People lifecycle core — the one command that writes people state.

Every writing operation runs under the caller's lock (`--lock process|lint|resolve`,
checked as `_sources/.processing.lock` / `.lint.lock` / `.resolve.lock` under
`--root`; with `--lock-token T` the lock must be the one of that token, so that a run
that lost its lock decides nothing any more). Output is one JSON object on stdout. Exit codes: 0 success, 2 bad
arguments, 3 lock not held, 4 state changed underneath, 6 any other refusal
(`{"error": "E_…", "message": …}`).

Every decision is written before its edits (write-ahead): an operation reads
state, computes its edits on a staged copy of the files it touches, appends the
decision, then applies the edits. An interrupted operation leaves a decision
that `apply-pending` finishes.

Pure logic lives in `people_lib.py`; this file reads state, orders the steps and
writes.

Usage:
  python3 people_core.py append-occurrence --lock process --json-file PATH
  python3 people_core.py attach --lock resolve --candidate X [--candidate Y] --person PID --basis owner --by resolve
  python3 people_core.py create --lock resolve --candidate X --id PID --name NAME [--role R] [--org O] --origin personal --is-sensitive false --context-file PATH --basis owner --by resolve [--accept-conflicts]
  python3 people_core.py dismiss --lock resolve --candidate X --reason one_off --by resolve
  python3 people_core.py detach --lock resolve --candidate X --by resolve
  python3 people_core.py correct --lock resolve --json-file PATH --by resolve
  python3 people_core.py apply-known --lock lint --by lint
  python3 people_core.py link-mechanical --lock lint --by lint
  python3 people_core.py scan-plan --json
  python3 people_core.py judge --lock lint --by lint --json-file PATH
  python3 people_core.py queue-plan --json
  python3 people_core.py round-plan [--size N] --out DIR
  python3 people_core.py render-queue --lock lint --texts-file PATH
  python3 people_core.py index --json --out PATH
  python3 people_core.py recognize --name-display NAME [--surname S] --json
  python3 people_core.py candidate-id --record-id R --created YYYY-MM-DD --name-display NAME --ordinal N
  python3 people_core.py state [--candidate X] --json
  python3 people_core.py link|unlink --lock lint --candidate X --target Y --by lint --role-conflict false [--evidence E]
  python3 people_core.py propose --lock lint --candidate X --person PID --basis context --by lint --evidence E
  python3 people_core.py create-eligible --anchor X
  python3 people_core.py check --scope all|files [--files F ...] [--registry-before PATH] [--fail] --json
  python3 people_core.py apply-pending --lock lint
  python3 people_core.py recount --lock lint
  (every command also takes --root PATH)
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from _common import configure_std_streams
import people_lib as pl

_ENGINE = str(Path(__file__).resolve().parents[3] / "scripts")
if _ENGINE not in sys.path:
    sys.path.append(_ENGINE)
from lib import locks  # noqa: E402

DEFAULT_ROOT = Path(__file__).resolve().parents[2]

LOCK_FILES = {skill: locks.LOCKS[skill][0] for skill in ("process", "lint", "resolve")}

EXIT_OK = 0
EXIT_ARGS = 2
EXIT_LOCK = 3
EXIT_STATE = 4
EXIT_DATA = 6

MENTIONS_SECTION = "## Упоминания"


class CoreError(Exception):
    def __init__(self, code: str, message: str = "", exit_code: int = EXIT_DATA, **details):
        super().__init__(message or code)
        self.code = code
        self.message = message
        self.exit_code = exit_code
        self.details = details


utc_now = pl.utc_now


def require_lock(root: Path, lock: str, token: str | None = None) -> None:
    problem = locks.token_problem(root, lock, token)
    if problem:
        raise CoreError("E_LOCK_NOT_HELD", problem, exit_code=EXIT_LOCK)


def profile_rel(pid: str) -> str:
    return f"{pl.PROFILE_DIR}/{pid}.md"


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

@dataclass
class State:
    occurrences: list[dict]
    by_cid: dict[str, list[dict]]
    folded: pl.Fold
    rows: list[pl.LiveRow]

    def first(self, cid: str) -> dict:
        return self.by_cid[cid][0]

    def files(self, cid: str) -> list[str]:
        """The files that hold this mention: the occurrence's own, without those
        where every place turned out to name somebody else."""
        cstate = self.candidate_state(cid)
        gone = set((cstate.terminal or {}).get("dropped") or [])
        return [rel for rel in self.mention_files(cid) if rel not in gone]

    def mention_files(self, cid: str) -> list[str]:
        """The same before the standing answer released any of them."""
        seen: list[str] = []
        for occ in self.by_cid.get(cid, []):
            for rel in occ.get("files") or []:
                if rel not in seen:
                    seen.append(rel)
        corrected = self.candidate_state(cid).corrected
        return [rel for rel in seen if rel not in corrected]

    def row(self, pid: str) -> pl.LiveRow | None:
        for row in self.rows:
            if row.id == pid:
                return row
        return None

    def candidate_state(self, cid: str) -> pl.CandidateState:
        return self.folded.states.get(cid) or pl.CandidateState(cid)


def load_state(root: Path) -> State:
    occurrences = [o for o in pl.read_jsonl(root / pl.BUFFER_REL) if o.get("schema") == 2]
    decisions = [d for d in pl.read_jsonl(root / pl.JOURNAL_REL) if d.get("schema") == 1]
    by_cid: dict[str, list[dict]] = {}
    for occ in sorted(occurrences, key=lambda o: o.get("captured_at") or ""):
        by_cid.setdefault(occ["candidate_id"], []).append(occ)
    folded = pl.fold(occurrences, decisions, resolve_pid=pl.successor_resolver(root))
    return State(occurrences, by_cid, folded, pl.live_registry_rows(root))


# ---------------------------------------------------------------------------
# Staging: edits are computed and proven against a copy before anything is written
# ---------------------------------------------------------------------------

def readable(rel: str, read) -> str | None:
    """The text `read` gives for a profile, None when there is no file. One that
    exists and cannot be read is an error: it holds the aliases, and a person
    without them is somebody else to a comparison of names."""
    try:
        text = read()
        if text is not None:
            pl.fm_items(text, "aliases")
        return text
    except (OSError, UnicodeDecodeError, pl.PeopleError) as exc:
        raise CoreError("E_PROFILE_UNREADABLE", f"{rel} exists and cannot be read ({exc.__class__.__name__}): "
                                                "repair the file and repeat", path=rel) from exc


def profile_text(root: Path, pid: str) -> str | None:
    rel = profile_rel(pid)
    return readable(rel, lambda: pl._read_text(root / rel) if (root / rel).is_file() else None)


class Stage:
    """A lazily populated copy of the files an operation touches. Edits are
    applied here first; a drift here means nothing is written to the base."""

    def __init__(self, root: Path):
        self.root = root
        self.dir = Path(tempfile.mkdtemp(prefix="people-core-stage-"))
        self._copied: set[str] = set()

    def close(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)

    def __enter__(self) -> "Stage":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _ensure(self, rel: str) -> None:
        if rel in self._copied:
            return
        self._copied.add(rel)
        src = self.root / rel
        if src.is_file():
            dst = self.dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)

    def text(self, rel: str) -> str | None:
        self._ensure(rel)
        path = self.dir / rel
        if not path.is_file():
            return None
        return path.read_text(encoding="utf-8").replace("\r\n", "\n")

    def profile(self, pid: str) -> str | None:
        return readable(profile_rel(pid), lambda: self.text(profile_rel(pid)))

    def exists(self, rel: str) -> bool:
        self._ensure(rel)
        return (self.dir / rel).is_file()

    def apply(self, edit: dict) -> None:
        for rel in edit_paths(edit):
            self._ensure(rel)
        try:
            pl.apply_edit(self.dir, edit)
        except pl.EditDrift as exc:
            raise CoreError("E_EDIT_DRIFT", str(exc), **exc.details) from exc


def edit_paths(edit: dict) -> list[str]:
    if edit["kind"] in ("row-insert", "row-delete", "row-move"):
        return [pl.REGISTRY_REL]
    return [edit["path"]]


# ---------------------------------------------------------------------------
# Journal: snapshot, write-ahead commit
# ---------------------------------------------------------------------------

def journal_snapshot(root: Path) -> str:
    path = root / pl.JOURNAL_REL
    data = path.read_bytes() if path.is_file() else b""
    return hashlib.sha256(data).hexdigest()


def commit(root: Path, decisions: list[dict], snapshot: str, count: bool = True) -> None:
    """Stamp and append `decisions`, then apply their edits, then recount. Refuses with
    `E_STATE_CHANGED` when the journal moved since `snapshot` was taken.

    `count=False` is for a caller that commits many times in a row and recounts
    once itself: the count reads every note of the base."""
    if journal_snapshot(root) != snapshot:
        raise CoreError("E_STATE_CHANGED", "the decision journal changed while this operation was planned",
                        exit_code=EXIT_STATE)
    journal = root / pl.JOURNAL_REL
    rows = pl.read_jsonl(journal)
    taken = {row.get("decision_id") for row in rows}
    line = pl.journal_lines(journal)
    for d in decisions:
        # §5.6.1/§5.7: the id carries the line the decision takes, and ts only grows.
        line += 1
        d["ts"] = pl.next_ts(rows, now=d["ts"])
        d["decision_id"] = pl.decision_id(d["candidate_id"], d["action"], d["target"], d["ts"], line)
        if d["decision_id"] in taken:
            raise CoreError("E_DECISION_ID_TAKEN", f"{d['decision_id']} is already in the journal")
        errors = pl.validate_decision(d, line=line)
        if errors:
            raise CoreError("E_SCHEMA", "; ".join(errors))
        taken.add(d["decision_id"])
        rows.append(d)
    for d in decisions:
        pl.append_jsonl(journal, d)
    for d in decisions:
        for edit in d["edits"]:
            pl.apply_edit(root, edit)
    if count and needs_recount(decisions):
        recount(root)


def needs_recount(decisions: list[dict]) -> bool:
    """§9.1: `recount` runs only when a decision changes `people:` or a registry row."""
    return any(e["kind"] in ("row-insert", "row-delete", "row-move")
               or (e["kind"] in ("fm-add", "fm-remove") and e.get("field") == "people")
               for d in decisions for e in d.get("edits") or [])


def make_decision(action: str, cid: str | None, target: str | None, basis: str, by: str,
                  ts: str, edits: list[dict], **fields) -> dict:
    automatic = by in ("process", "lint", "backfill") and basis != "owner"
    decision = {
        "schema": 1, "decision_id": pl.decision_id(cid, action, target, ts, 1), "ts": ts,
        "candidate_id": cid, "action": action, "target": target, "basis": basis, "by": by,
        "policy": "auto" if automatic else None, "reason": None, "name_full_key": None,
        "role_conflict": None, "evidence": None, "edits": edits, "reverses": None, "gate": None,
    }
    decision.update(fields)
    return decision


# ---------------------------------------------------------------------------
# attach (§9.2, §9.3, §12.2)
# ---------------------------------------------------------------------------

def note_meta(rel: str, text: str) -> tuple[str, str, str]:
    note_id = pl.fm_scalar(text, "id") or Path(rel).stem
    title = pl.fm_scalar(text, "title") or note_id
    created = pl._frontmatter_created(text) or ""
    return note_id, title, created


def namesake_offsets(stage: Stage, state: State, cid: str, pid: str, person_name: str,
                     files: list[str]) -> dict[str, set[int]]:
    """`{file: starts of forms}` of the places a link to `pid` would sign for a
    namesake: the name is followed there by the surname of another registry person
    with the same first name. Empty when no place would be left — then that name
    is the very mention the answer is about."""
    occ = state.first(cid)
    own, others = pl.namesake_surnames(registry_people(stage.root, state), pid, person_name,
                                       occ.get("surname_display"), stage.profile(pid))
    out: dict[str, set[int]] = {}
    left = False
    for rel in files:
        text = stage.text(rel) or ""
        for form in pl.marker_forms(text, cid, occ["name_display"]):
            word = pl.next_surname(text, form.end)
            if word and pl.names_namesake(word, own, others):
                out.setdefault(rel, set()).add(form.start)
            else:
                left = True
    return out if left else {}


def stamp_marks(stage: Stage, edits: list[dict], cid: str, rels, bound: str) -> None:
    """Record on the `body` edits of `rels` how many markers of `cid` the whole
    decision leaves there: at most (`max`) after a link, at least (`min`) after an undo."""
    for edit in edits:
        if edit["kind"] == "body" and edit["path"] in rels:
            edit["marks"] = {"candidate": cid, bound: pl.marker_count(stage.text(edit["path"]), cid)}


def link_edits(stage: Stage, state: State, cid: str, pid: str, basis: str,
               person_name: str, ts: str, files: list[str] | None = None,
               released: dict[str, set[int]] | None = None) -> tuple[list[dict], list[str]]:
    """`(edits, dropped)`: the edits that link one open candidate to `pid`, proven
    on `stage` as they are built so the next candidate sees them, and the files
    that take no link. `released` names the places that take none; without it they
    are the ones a namesake's surname follows. `ts` is the decision's, for the
    profile it may write.

    A file that holds the mention only as a pending entry is linked when its text
    names the person, or when it is the file the mention was heard in — that one
    may not repeat the name. Any other loses the entry and takes no link: being
    derived from the record does not make a note about everybody the record heard."""
    occ = state.first(cid)
    heard_in = (occ.get("files") or [None])[0]
    person = pl.PersonRecord(pid, person_name, tuple(
        pl._safe_items(stage.profile(pid) or "", "aliases")))
    files = state.files(cid) if files is None else files
    namesakes = (namesake_offsets(stage, state, cid, pid, person_name, files)
                 if released is None else released)
    dropped: list[str] = []
    out: list[dict] = []

    def add(edit: dict) -> None:
        if edit["kind"] in ("fm-add", "fm-remove"):
            edit["field_lines_before"] = pl.fm_field_lines(stage.text(edit["path"]) or "", edit["field"])
        stage.apply(edit)
        out.append(edit)

    def add_reference(rel: str, field: str, item: str) -> None:
        """The person's id in a list of a note, with the plain links to them already
        there: an undo gives the field back although those links stay."""
        links = pl.plain_links(stage.text(rel) or "", pid)
        add({"kind": "fm-add", "path": rel, "field": field, "item": item, **({"beside": links} if links else {})})

    p5_lines: list[tuple[str, str]] = []
    for rel in files:
        text = stage.text(rel)
        if text is None:
            raise CoreError("E_SURFACE_MISSING", f"{rel} (a file of {cid}) does not exist")
        has_marker = pl.marker(cid) in text
        pending = cid in pl._safe_items(text, "people_pending")
        if not has_marker and not pending:
            raise CoreError("E_SURFACE_MISSING", f"{rel} carries neither a marker nor a pending link for {cid}")
        if has_marker:
            try:
                if rel in namesakes:
                    for edit in pl.marker_edits(text, rel, cid, occ["name_display"], to="released",
                                                only=lambda form: form.start in namesakes[rel]):
                        add(edit)
                for edit in pl.marker_edits(stage.text(rel), rel, cid, occ["name_display"],
                                            to="attached", pid=pid):
                    add(edit)
            except pl.PeopleError as exc:
                raise CoreError(exc.code, str(exc)) from exc
        if pending:
            add(pl.pending_removal(stage.text(rel), rel, cid))
        if rel in namesakes:
            stamp_marks(stage, out, cid, {rel}, "max")
        if (rel in namesakes and pl.marker(cid) not in stage.text(rel)
                or not has_marker and rel != heard_in and not pl.names_person(text, occ, person)):
            dropped.append(rel)
            continue
        text = stage.text(rel)
        if pid not in pl._safe_items(text, "people"):
            add_reference(rel, "people", pid)
        if f"person/{pid}" not in pl._safe_items(text, "tags"):
            add_reference(rel, "tags", f"person/{pid}")
        note_id, title, created = note_meta(rel, text)
        p5_lines.append((note_id, pl.p5_line(note_id, title, created, cid)))

    profile = profile_rel(pid)
    if not stage.exists(profile):
        archived = archived_profiles(stage.root, pid)
        if archived:
            raise CoreError("E_PROFILE_ARCHIVED", f"the profile of {pid} is in the archive while the person is "
                                                  f"live; move it back to {profile}", path=archived[0])
        content = profile_from_row(stage.text(TEMPLATE_REL), state.row(pid), ts[:10])
        add({"kind": "profile-create", "path": profile,
             "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(), "content": content})
    # A line `/minder:mem:process` wrote for this note, without a marker, is the
    # same mention as ours: it is replaced rather than joined, so one mention
    # leaves one line in the profile the owner reads. Ours takes the place of the
    # first, so an undo in any order puts each line back where it stood. A line that
    # says something of its own keeps its words: the first takes the marker as it
    # stands, another one stays.
    for note_id, plain in p5_lines:
        def told(line: str) -> bool:
            return line.rstrip() != plain.replace(pl.marker(cid), "")

        text = stage.text(profile) or ""
        lines = text.split("\n")
        start, end = pl.section_bounds(lines, MENTIONS_SECTION) or (0, 0)
        ours = [i for i in pl.unmarked_mention_lines(lines, note_id) if start < i < end]
        replaced = next((i for i in ours if told(lines[i])), ours[0] if ours else None)
        line, taken = plain, None
        if replaced is not None and told(lines[replaced]):
            taken = lines[replaced]
            line = taken.rstrip() + pl.marker(cid)
        add({"kind": "line-insert", "path": profile, "section": MENTIONS_SECTION, "line": line,
             **({"place": pl.line_place(lines, replaced)} if replaced is not None else {}), **missing_section(text)})
        equal: set[str] = set()
        while True:
            lines = (stage.text(profile) or "").split("\n")
            written = [i for i in pl.unmarked_mention_lines(lines, note_id)
                       if lines[i] == taken or not told(lines[i])]
            if not written:
                break
            old = lines[written[0]]
            twins = lines.count(old) - 1
            equal |= {old} if twins else set()
            add({"kind": "line-delete", "path": profile, "section": MENTIONS_SECTION, "line": old,
                 "place": pl.line_place(lines, written[0]), **({"twins": twins} if old in equal else {})})

    if basis == "owner":
        first, surname, display = pl.occurrence_name(occ)
        if surname and display and display not in pl._safe_items(stage.text(profile) or "", "aliases"):
            if pl.compare_names(first, surname, pl.PersonRecord(pid, person_name)) != "same":
                add({"kind": "fm-add", "path": profile, "field": "aliases", "item": display})
    return out, dropped


def missing_section(profile: str) -> dict:
    """The field of a `line-insert` that gives a profile the mentions section it lacks."""
    if pl.section_bounds(profile.split("\n"), MENTIONS_SECTION) is not None:
        return {}
    return {"made": pl.made_section(profile, MENTIONS_SECTION)}


def decision_times(root: Path, ts: str | None = None):
    """The `ts` each next decision of one run will carry in the journal, whose last
    line may be ahead of this clock: what an edit says about its day is decided
    before the decision is written."""
    rows = pl.read_jsonl(root / pl.JOURNAL_REL)
    while True:
        ts = pl.next_ts(rows, now=ts)
        rows = [{"ts": ts}]
        yield ts


def dropped_field(dropped: list[str]) -> dict:
    return {"dropped": dropped} if dropped else {}


def refuse_undone(cid: str, undone: bool) -> None:
    """A run does not give a mention an answer its owner took back (§6)."""
    if undone:
        raise CoreError("E_UNDONE", f"the owner has taken this answer back for {cid}; only they give it again")


def plan_attach(root: Path, candidates: list[str], pid: str, basis: str, by: str,
                evidence: str | None = None, ts: str | None = None) -> list[dict]:
    state = load_state(root)
    if state.row(pid) is None:
        raise CoreError("E_PERSON_NOT_LIVE", f"{pid} is not a live person in the registry")
    resolve = successor_resolver(root)
    people = person_records(root, state) if basis != "owner" else []
    todo: list[str] = []
    for cid in candidates:
        if cid not in state.by_cid:
            raise CoreError("E_UNKNOWN_CANDIDATE", f"{cid} is not in the occurrence buffer")
        cstate = state.candidate_state(cid)
        if cstate.state == "ATTACHED" and cstate.pid == pid:
            continue
        if cstate.state != "OPEN":
            raise CoreError("E_NOT_OPEN", f"{cid} is {cstate.state}")
        if any(pid in (o.get("exclude_ids") or []) for o in state.by_cid[cid]):
            raise CoreError("E_EXCLUDED", f"the text of {cid} excludes {pid}")
        if basis != "owner" and pl.is_question(people, state.by_cid[cid], pid):
            raise CoreError("E_NAME_QUESTION", f"the name of {cid} is a question about somebody in the registry: "
                                               "only the owner says who it is")
        if basis != "owner":
            refuse_undone(cid, pl.taken_back(cstate, pid, resolve))
        todo.append(cid)
    if not todo:
        return []
    decisions: list[dict] = []
    with Stage(root) as stage:
        for cid, ts in zip(todo, decision_times(root, ts)):
            edits, dropped = link_edits(stage, state, cid, pid, basis, state.row(pid).cells.get("Name", ""), ts)
            proof = evidence if evidence is not None else (
                state.first(cid).get("proposal_evidence") if basis == "context" else None)
            decisions.append(make_decision("attach", cid, pid, basis, by, ts, edits, evidence=proof,
                                           **dropped_field(dropped)))
    return decisions


def cmd_attach(args) -> dict:
    root = Path(args.root)
    require_lock(root, args.lock, getattr(args, "lock_token", None))
    snapshot = journal_snapshot(root)
    decisions = plan_attach(root, args.candidate, args.person, args.basis, args.by, args.evidence)
    if not decisions:
        return {"noop": True}
    commit(root, decisions, snapshot)
    return {"decisions": [d["decision_id"] for d in decisions]}


# ---------------------------------------------------------------------------
# Registry reads shared by create, detach and apply-known
# ---------------------------------------------------------------------------

def registry_people(root: Path, state: State) -> list[pl.PersonRecord]:
    return pl.registry_people(root, state.rows)


def names_owner(people: list[pl.PersonRecord], first: str | None, surname: str | None) -> bool:
    """Whether a full name is the owner's. The owner is in nearly every record
    and is no row of `## People`, so nothing else recognises them: without this
    they come back as a stranger to be asked about. A bare first name is not
    enough — somebody else may carry it."""
    if not first or not surname:
        return False
    return any(person.owner and pl.compare_names(first, surname, person) == "same" for person in people)


def retired_ids(root: Path) -> list[str]:
    from _common import parse_people_registry
    return sorted(pid for pid, entry in parse_people_registry(root).items()
                  if entry.category == "consolidated")


def successor_resolver(root: Path):
    return pl.successor_resolver(root)


# ---------------------------------------------------------------------------
# create (§9.2, §9.6, §5.11, §15.1)
# ---------------------------------------------------------------------------

TEMPLATE_REL = "5_meta/templates/person-template.md"


def role_line(role: str | None, org: str | None) -> str:
    if role and org:
        return f"{role} @ {org}"
    if role:
        return role
    if org:
        return f"@ {org}"
    return "—"


_TAG_VALUE_RE = re.compile(r"[\w-]+\Z")
_EMPTY_CELLS = ("", "-", "–", "—")
_SCALAR_LINE_RE = re.compile(r'^(name|role|org):\s*"?\{(?:name|role|org)\}"?\s*$')


def render_profile(template_text: str, pid: str, name: str, role: str | None, org: str | None,
                   origin: str, is_sensitive: bool, context: str, day: str) -> str:
    """The person template filled in; `day` is the day of the decision that makes
    the profile (`YYYY-MM-DD`, UTC)."""
    lines = template_text.replace("\r\n", "\n").split("\n")
    start = next((i for i, line in enumerate(lines) if line.strip() == "```markdown"), None)
    if start is None:
        raise CoreError("E_TEMPLATE_MISSING", f"{TEMPLATE_REL} has no ```markdown block")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].strip() == "```"), None)
    if end is None:
        raise CoreError("E_TEMPLATE_MISSING", f"{TEMPLATE_REL}: the ```markdown block is not closed")
    block = [line for line in lines[start + 1:end]
             if not ((not role and "{role}" in line) or (not org and "{org}" in line))]
    # A role is often a phrase; a tag is one token, and a phrase with a colon in
    # it is not even a string to a YAML reader.
    for key, value in (("{role}", role), ("{org}", org)):
        if value and not _TAG_VALUE_RE.match(value):
            block = [line for line in block if not re.match(r"\s*- \w+/" + re.escape(key) + r"\s*$", line)]
    scalars = {"name": name, "role": role or "", "org": org or ""}
    block = [_SCALAR_LINE_RE.sub(lambda m: f"{m.group(1)}: {pl.yaml_scalar(scalars[m.group(1)])}", line)
             for line in block]
    text = "\n".join(block) + "\n"
    for key, value in (("{id}", pid), ("{name}", name), ("{role_line}", role_line(role, org)),
                       ("{role}", role or ""), ("{org}", org or ""), ("{origin}", origin),
                       ("{is_sensitive}", "true" if is_sensitive else "false"), ("{day}", day),
                       ("{context}", context.strip())):
        text = text.replace(key, value)
    return text


ROW_PROFILE_CONTEXT = "Профиль создан по строке реестра."


def _row_value(row, column: str) -> str:
    """A registry cell as a fact: a dash stands for «nothing is written here»."""
    value = row.cells.get(column, "").strip()
    return "" if value in _EMPTY_CELLS else value


def profile_from_row(template: str | None, row, day: str) -> str:
    """The profile of a person whose registry row has none: what the row says and
    nothing else, so nobody reads a guess as the owner's word."""
    if template is None:
        raise CoreError("E_TEMPLATE_MISSING", f"{TEMPLATE_REL} does not exist")
    return render_profile(template, row.id, _row_value(row, "Name") or row.id, _row_value(row, "Role") or None,
                          _row_value(row, "Org") or None, "personal", False, ROW_PROFILE_CONTEXT, day)


def archived_profiles(root: Path, pid: str) -> list[str]:
    """Files of `4_archive/` that are this person's profile: the name of the file
    and its own `id:` both say so."""
    return sorted(path.relative_to(root).as_posix() for path in (root / "4_archive").rglob(f"{pid}.md")
                  if pl.fm_scalar(pl._safe_text(root, path.relative_to(root).as_posix()) or "", "id") == pid)


def name_conflicts(name: str, people: list[pl.PersonRecord]) -> list[str]:
    """Registry people blocking an owner's create under R3/R4 (same surname
    stem, or a first name in common with a surname within the distance)."""
    tokens = name.split()
    if len(tokens) < 2:
        return []
    stem = pl.surname_stem(tokens[-1])
    out: list[str] = []
    for person in people:
        _, pstem = pl.person_keys(person.name)
        if pstem is None:
            continue
        if pstem == stem or (pl.share_key(tokens[0], person.name.split()[0]) and pl.levenshtein(pstem, stem) <= pl.SURNAME_DISTANCE_MAX):
            out.append(person.id)
    return sorted(set(out))


def _created_into(state: State, cid: str, pid: str) -> bool:
    cstate = state.candidate_state(cid)
    return (cstate.state == "ATTACHED" and cstate.pid == pid
            and (cstate.terminal or {}).get("action") == "create")


def plan_create(root: Path, candidates: list[str], pid: str, name: str, role: str | None,
                org: str | None, origin: str, is_sensitive: bool, context: str, basis: str,
                by: str, accept_conflicts: bool = False, evidence: str | None = None,
                ts: str | None = None) -> list[dict]:
    from _common import owner_identity

    state = load_state(root)
    if not pl.REGISTRY_ID_SHAPE.match(pid):
        raise CoreError("E_ID_INVALID", f"{pid!r} is not a person id (lowercase letters, digits, hyphens)")
    if candidates and all(_created_into(state, cid, pid) for cid in candidates):
        return []
    in_journal = any(d.get("action") == "create" and d.get("target") == pid for d in state.folded.decisions)
    if (state.row(pid) is not None or pid == owner_identity(root) or pid in retired_ids(root)
            or (root / profile_rel(pid)).exists() or in_journal):
        raise CoreError("E_ID_TAKEN", f"{pid} is already a person, the owner, a retired id, a profile "
                                      f"or the target of a create in the journal")
    for cid in candidates:
        if cid not in state.by_cid:
            raise CoreError("E_UNKNOWN_CANDIDATE", f"{cid} is not in the occurrence buffer")
        if state.candidate_state(cid).state != "OPEN":
            raise CoreError("E_NOT_OPEN", f"{cid} is {state.candidate_state(cid).state}")

    people = person_records(root, state)
    if basis == "rule":
        for cid in candidates:
            refuse_undone(cid, any(d["action"] == "create" for d in state.candidate_state(cid).undone))
        occurrences = [o for cid in candidates for o in state.by_cid[cid]]
        links = pl.live_links(state.folded.decisions, members=set(candidates))
        verdict = pl.create_eligible(occurrences, links, people, retired_ids(root))
        if not verdict["eligible"]:
            raise CoreError("E_NOT_ELIGIBLE", "the auto-create rule does not hold",
                            failed_rules=verdict["failed_rules"])
        if evidence is None and verdict["occurrence"]:
            evidence = verdict["occurrence"].get("quote")
    else:
        conflicts = name_conflicts(name, people)
        if conflicts and not accept_conflicts:
            raise CoreError("E_CONFLICT", "a registry person shares or nearly shares this surname",
                            conflicts=conflicts)

    times = decision_times(root, ts)
    ts = next(times)
    decisions: list[dict] = []
    with Stage(root) as stage:
        template = stage.text(TEMPLATE_REL)
        if template is None:
            raise CoreError("E_TEMPLATE_MISSING", f"{TEMPLATE_REL} does not exist")
        content = render_profile(template, pid, name, role, org, origin, is_sensitive, context, ts[:10])
        birth = [
            {"kind": "row-insert", "section": "## People", "id": pid,
             "cells": {"ID": pid, "Name": name, "Role": role or "", "Org": org or "",
                       "Profile": f"[[{pid}]]"}},
            {"kind": "profile-create", "path": profile_rel(pid),
             "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(), "content": content},
        ]
        for edit in birth:
            stage.apply(edit)
        for index, cid in enumerate(candidates):
            ts = ts if index == 0 else next(times)
            links, dropped = link_edits(stage, state, cid, pid, basis, name, ts)
            edits = (birth if index == 0 else []) + links
            decisions.append(make_decision("create", cid, pid, basis, by, ts, edits,
                                           evidence=evidence if basis == "rule" else None,
                                           **dropped_field(dropped)))
    return decisions


def cmd_create(args) -> dict:
    root = Path(args.root)
    require_lock(root, args.lock, getattr(args, "lock_token", None))
    try:
        context = Path(args.context_file).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise CoreError("E_CONTEXT_MISSING", f"{args.context_file}: {exc.__class__.__name__}") from exc
    snapshot = journal_snapshot(root)
    decisions = plan_create(root, args.candidate, args.id, args.name, args.role, args.org,
                            args.origin, args.is_sensitive == "true", context, args.basis, args.by,
                            args.accept_conflicts, args.evidence)
    if not decisions:
        return {"noop": True}
    commit(root, decisions, snapshot)
    return {"person": args.id, "decisions": [d["decision_id"] for d in decisions]}


# ---------------------------------------------------------------------------
# dismiss (§9.2, §12.3)
# ---------------------------------------------------------------------------

def dismiss_edits(stage: Stage, state: State, cid: str) -> list[dict]:
    occ = state.first(cid)
    out: list[dict] = []
    for rel in state.files(cid):
        text = stage.text(rel)
        if text is None:
            raise CoreError("E_SURFACE_MISSING", f"{rel} (a file of {cid}) does not exist")
        has_marker = pl.marker(cid) in text
        pending = cid in pl._safe_items(text, "people_pending")
        if not has_marker and not pending:
            raise CoreError("E_SURFACE_MISSING", f"{rel} carries neither a marker nor a pending link for {cid}")
        edits: list[dict] = []
        if has_marker:
            try:
                edits += pl.marker_edits(text, rel, cid, occ["name_display"], to="released")
            except pl.PeopleError as exc:
                raise CoreError(exc.code, str(exc)) from exc
        if pending:
            edits.append(pl.pending_removal(text, rel, cid))
        for edit in edits:
            stage.apply(edit)
        out += edits
    return out


def dismissal_key(occ: dict) -> str | None:
    first, surname, _ = pl.occurrence_name(occ)
    if not surname:
        return None
    return f"{pl.first_key(first)}|{pl.surname_stem(surname)}"


def plan_dismiss(root: Path, candidates: list[str], reason: str, by: str, basis: str = "owner",
                 ts: str | None = None, stage: Stage | None = None, state: State | None = None) -> list[dict]:
    state = state or load_state(root)
    todo: list[str] = []
    for cid in candidates:
        if cid not in state.by_cid:
            raise CoreError("E_UNKNOWN_CANDIDATE", f"{cid} is not in the occurrence buffer")
        cstate = state.candidate_state(cid)
        if cstate.state == "DISMISSED" and cstate.reason == reason:
            continue
        if cstate.state != "OPEN":
            raise CoreError("E_NOT_OPEN", f"{cid} is {cstate.state}")
        todo.append(cid)
    if not todo:
        return []
    ts = ts or utc_now()
    own_stage = stage is None
    stage = stage or Stage(root)
    try:
        decisions = []
        for cid in todo:
            edits = dismiss_edits(stage, state, cid)
            # Only «not a person» becomes a key. It judges the name itself and
            # holds tomorrow; «a one-off mention» judges one case, and carrying
            # it forward would silence the very signal that the person is worth
            # making — the name coming back.
            key = (dismissal_key(state.first(cid))
                   if basis == "owner" and reason == "not_person" else None)
            decisions.append(make_decision("dismiss", cid, None, basis, by, ts, edits,
                                           reason=reason, name_full_key=key))
        return decisions
    finally:
        if own_stage:
            stage.close()


def cmd_dismiss(args) -> dict:
    root = Path(args.root)
    require_lock(root, args.lock, getattr(args, "lock_token", None))
    snapshot = journal_snapshot(root)
    decisions = plan_dismiss(root, args.candidate, args.reason, args.by)
    if not decisions:
        return {"noop": True}
    commit(root, decisions, snapshot)
    return {"decisions": [d["decision_id"] for d in decisions]}


# ---------------------------------------------------------------------------
# detach (§9.2, §5.6.2 «detach хранит свои правки», §6 T13/T14)
# ---------------------------------------------------------------------------

def field_history(state: State, edits: list[dict], attached: dict[str, set[str]],
                  resolve) -> tuple[dict, list[dict]]:
    """What the journal knows of the lists the reversed `edits` touch: for every id
    it put there and has not taken out, the `Origin`, and all its edits of those
    files, oldest first. With them go the edits that made a section or took it away."""
    touched = {e["path"] for e in edits if "path" in e}
    made = {d.get("decision_id"): i for i, d in enumerate(state.folded.decisions)}
    given = {cid: made.get((state.candidate_state(cid).terminal or {}).get("decision_id"), -1) for cid in attached}
    origins: dict[tuple[str, str, str], pl.Origin] = {}
    past: list[dict] = []
    for i, d in enumerate(state.folded.decisions):
        past += [e for e in d.get("edits") or [] if "made" in e and e["path"] in touched]
        for edit in pl.translate_edits([e for e in d.get("edits") or []
                                        if e["kind"] in ("fm-add", "fm-remove") and e["path"] in touched], resolve):
            past.append(edit)
            key = (edit["path"], edit["field"], edit["item"])
            if edit["kind"] == "fm-remove":
                origins.pop(key, None)
            # Two people merged into one put one id there twice; the first brought it.
            elif edit["field"] in ("people", "tags") and key not in origins:
                origins[key] = pl.Origin(edit, {c: files for c, files in attached.items() if given[c] >= i})
    return origins, past


def plan_detach(root: Path, cid: str, by: str, ts: str | None = None) -> list[dict]:
    state = load_state(root)
    if cid not in state.by_cid:
        raise CoreError("E_UNKNOWN_CANDIDATE", f"{cid} is not in the occurrence buffer")
    cstate = state.candidate_state(cid)
    if cstate.state == "FORGOTTEN":
        raise CoreError("E_FORGOTTEN", f"{cid} belongs to a forgotten person; nothing can be detached")
    terminal = cstate.terminal
    if terminal is None or terminal.get("action") not in ("attach", "create", "dismiss"):
        raise CoreError("E_NOTHING_TO_DETACH", f"{cid} has no decision to reverse")
    target = terminal.get("target")
    resolve = successor_resolver(root)
    # A merge leaves both ids in the journal: whoever now holds the same live
    # person keeps the person in the note.
    attached = {other: set(state.files(other)) for other, s in state.folded.states.items()
                if other != cid and s.state == "ATTACHED" and pl._same_person(s.pid, target, resolve)}
    try:
        introduced, past = field_history(state, terminal["edits"], attached, resolve)
        inverse = pl.inverse_edits(root, terminal["edits"], attached=attached,
                                   resolve_pid=resolve, person=target,
                                   introduced=introduced, past=past)
    except pl.EditDrift as exc:
        raise CoreError("E_EDIT_DRIFT", str(exc), **exc.details) from exc
    except pl.PeopleError as exc:
        raise CoreError(exc.code, str(exc), **exc.details) from exc
    with Stage(root) as stage:
        for edit in inverse:
            stage.apply(edit)
        # A link the conversion of the history made left no trace of the mention
        # in the text: without a pending entry the open mention has no place in
        # the note, and no answer could be written for it again.
        for rel in state.files(cid):
            text = stage.text(rel)
            if (text is None or pl._split_frontmatter(text) is None or pl.marker(cid) in text
                    or cid in pl._safe_items(text, "people_pending")):
                continue
            edit = {"kind": "fm-add", "path": rel, "field": "people_pending", "item": cid,
                    "field_lines_before": pl.fm_field_lines(text, "people_pending")}
            stage.apply(edit)
            inverse.append(edit)
        stamp_marks(stage, inverse, cid,
                    {e["path"] for e in terminal["edits"] if "marks" in e}, "min")
    ts = ts or utc_now()
    return [make_decision("detach", cid, target, "owner", by, ts, inverse,
                          reverses=terminal["decision_id"])]


KEPT = "="  # what a place not named in a correction becomes: what it is


def plan_correct(root: Path, cid: str, places, by: str, ts: str | None = None) -> list[dict]:
    """Take single places of a mention away from it (§6): they name somebody else,
    so they lose the marker or become a link to the person they do name.

    An open mention gets one `correct` decision. Under a standing link the answer
    is undone, the places are taken out and the same answer is given again to
    exactly the other places it held: two decisions, so the journal describes the
    text as it stands and nothing puts the link back."""
    from _common import owner_identity

    state = load_state(root)
    if cid not in state.by_cid:
        raise CoreError("E_UNKNOWN_CANDIDATE", f"{cid} is not in the occurrence buffer")
    cstate = state.candidate_state(cid)
    if cstate.state not in ("ATTACHED", "OPEN"):
        raise CoreError("E_NOT_MARKED", f"{cid} is {cstate.state}; its places carry no marker to correct")
    if not isinstance(places, list) or not places or not all(
            isinstance(p, dict) and isinstance(p.get("path"), str) and type(p.get("line")) is int
            and type(p.get("n", 1)) is int and pl._opt_str(p.get("person")) for p in places):
        raise CoreError("E_SCHEMA", 'places: [{"path", "line": 1-based, "n": which one on the line '
                                    '(optional), "person": id (optional)}]')
    terminal = cstate.terminal
    pid = successor_resolver(root)(terminal["target"]) if terminal else None
    if terminal and state.row(pid) is None:
        raise CoreError("E_PERSON_NOT_LIVE", f"{pid} is not a live person in the registry")
    display = state.first(cid)["name_display"]
    owner = owner_identity(root)

    # What becomes of every place, by its position in the text without markup:
    # KEPT, None (prose), or the id it becomes a link to.
    fate: dict[str, dict[int, str | None]] = {}
    forms_of = {}
    for rel in state.files(cid):
        text = pl._safe_text(root, rel)
        if text is not None:
            forms_of[rel] = (text, pl.marker_forms(text, cid, display))
            fate[rel] = {pl.plain_offset(text, f.end): KEPT for f in forms_of[rel][1]}
    for place in places:
        rel, to = place["path"], place.get("person")
        if to is not None and state.row(to) is None and to != owner:
            raise CoreError("E_PERSON_NOT_LIVE", f"{to} is not a live person in the registry")
        if to is not None and to == pid:
            raise CoreError("E_SCHEMA", f"{cid} is already linked to {pid}")
        text, forms = forms_of.get(rel, ("", []))
        forms = [f for f in forms if text.count("\n", 0, f.start) + 1 == place["line"]]
        if "n" in place:
            forms = forms[place["n"] - 1:place["n"]] if place["n"] > 0 else []
        if not forms:
            raise CoreError("E_PLACE_INVALID", f"{rel}:{place['line']} holds no such place of {cid}")
        for form in forms:
            fate[rel][pl.plain_offset(text, form.end)] = to
    if not any(to == KEPT for spots in fate.values() for to in spots.values()):
        raise CoreError("E_NOTHING_LEFT", f"no place of {cid} would be left; the whole answer is wrong: "
                                          + ("detach it and answer again" if terminal else "dismiss it"))

    times = decision_times(root, ts)
    ts = next(times)
    first = (plan_detach(root, cid, by, ts)[0] if terminal
             else make_decision("correct", cid, None, "owner", by, ts, []))
    corrected = {place["path"] for place in places}
    dropped: list[str] = []
    released: dict[str, set[int]] = {}
    with Stage(root) as stage:
        def add(edit: dict) -> None:
            if edit["kind"] in ("fm-add", "fm-remove"):
                edit["field_lines_before"] = pl.fm_field_lines(stage.text(edit["path"]) or "", edit["field"])
            stage.apply(edit)
            first["edits"].append(edit)

        for edit in first["edits"]:
            stage.apply(edit)
        for rel in state.mention_files(cid):
            text = stage.text(rel)
            if text is None:
                continue
            spots = fate.get(rel, {})
            # A place the standing answer had itself released stays released: "".
            order = [spots.get(pl.plain_offset(text, f.end), "") for f in pl.marker_forms(text, cid, display)]
            if sorted(map(str, spots.values())) != sorted(str(to) for to in order if to != ""):
                raise CoreError("E_EDIT_AMBIGUOUS", f"{rel}: the places of {cid} moved while it was undone")
            for to in sorted(set(order) - {KEPT, ""}, key=lambda v: v or ""):
                text = stage.text(rel)
                chosen = {f.start for f, end in zip(pl.marker_forms(text, cid, display), order) if end == to}
                try:
                    body = pl.marker_edits(text, rel, cid, display, to="relinked" if to else "released",
                                           pid=to, only=lambda f: f.start in chosen)
                except pl.PeopleError as exc:
                    raise CoreError(exc.code, str(exc)) from exc
                for edit in body:
                    add(edit)
                order = [end for end in order if end != to]
                if to is not None:
                    link_person(stage, add, rel, to, to == owner)
            rest = {f.start for f, end in zip(pl.marker_forms(stage.text(rel), cid, display), order) if end == ""}
            if rel in corrected and not order:
                dropped.append(rel)
                if cid in pl._safe_items(stage.text(rel), "people_pending"):
                    add(pl.pending_removal(stage.text(rel), rel, cid))
            elif rest:
                released[rel] = rest
        stamp_marks(stage, first["edits"], cid, corrected, "min" if terminal else "max")
        first.update(dropped_field(dropped))
        if not terminal:
            return [first]
        ts = next(times)
        edits, without = link_edits(stage, state, cid, pid, terminal["basis"],
                                    state.row(pid).cells.get("Name", ""), ts,
                                    files=[rel for rel in state.mention_files(cid) if rel not in dropped],
                                    released=released)
    return [first, make_decision("attach", cid, pid, terminal["basis"], by, ts, edits,
                                 evidence=terminal.get("evidence"), **dropped_field(without))]


def link_person(stage: Stage, add, rel: str, pid: str, is_owner: bool) -> None:
    """The entries a link to `pid` in `rel` brings: `people:`, the tag, the
    profile's mention line. The owner has neither a tag nor a line."""
    for field_name, item in (("people", pid),) + (() if is_owner else (("tags", f"person/{pid}"),)):
        if item not in pl._safe_items(stage.text(rel), field_name):
            add({"kind": "fm-add", "path": rel, "field": field_name, "item": item})
    profile = None if is_owner else stage.text(profile_rel(pid))
    if profile is None:
        return
    note_id, title, created = note_meta(rel, stage.text(rel))
    if not any((m := pl.MENTION_NOTE_RE.match(line)) and m.group(1) == note_id for line in profile.split("\n")):
        add({"kind": "line-insert", "path": profile_rel(pid), "section": MENTIONS_SECTION,
             "line": pl.p5_line(note_id, title, created), **missing_section(profile)})


def _line_count(root: Path, rel) -> int:
    text = pl._safe_text(root, rel) if isinstance(rel, str) else None
    return text.count("\n") if text is not None else 0


def _moved_places(root: Path, places, lines_at_start: dict[str, int]):
    """The places of one entry with their lines as the files stand now. A line in
    the input counts from the text before the run, and an earlier entry may have
    added a frontmatter line to the same note."""
    if not isinstance(places, list):
        return places
    return [dict(p, line=p["line"] + _line_count(root, p["path"]) - lines_at_start[p["path"]])
            if isinstance(p, dict) and p.get("path") in lines_at_start and type(p.get("line")) is int else p
            for p in places]


def cmd_correct(args) -> dict:
    root = Path(args.root)
    require_lock(root, args.lock, getattr(args, "lock_token", None))
    doc = _load_json_file(args.json_file)
    if not isinstance(doc, list) or not all(isinstance(e, dict) and isinstance(e.get("candidate_id"), str)
                                            for e in doc):
        raise CoreError("E_SCHEMA", 'correct input: [{"candidate_id", "places": [{"path", "line", "n", "person"}]}]')
    done: list[str] = []
    refused: list[dict] = []
    paths = {p["path"] for entry in doc if isinstance(entry.get("places"), list) for p in entry["places"]
             if isinstance(p, dict) and isinstance(p.get("path"), str)}
    lines_at_start = {rel: _line_count(root, rel) for rel in paths}
    try:
        for entry in doc:
            cid = entry["candidate_id"]
            snapshot = journal_snapshot(root)
            try:
                decisions = plan_correct(root, cid, _moved_places(root, entry.get("places"), lines_at_start), args.by)
            except (CoreError, pl.PeopleError) as exc:
                refused.append({"candidate_id": cid, "error": exc.code, "message": str(exc)})
                continue
            # One after the other: `apply-pending` can finish either alone, and
            # between the two the mention is open, which loses nothing.
            for decision in decisions:
                commit(root, [decision], snapshot, count=False)
                snapshot = journal_snapshot(root)
            done.append(cid)
    finally:
        if done:
            recount(root)
    return {"corrected": done, "refused": refused}


def cmd_detach(args) -> dict:
    root = Path(args.root)
    require_lock(root, args.lock, getattr(args, "lock_token", None))
    snapshot = journal_snapshot(root)
    decisions = plan_detach(root, args.candidate, args.by)
    commit(root, decisions, snapshot)
    return {"decisions": [d["decision_id"] for d in decisions]}


# ---------------------------------------------------------------------------
# apply-known (§12.2, §12.3)
# ---------------------------------------------------------------------------

def live_dismissal_keys(state: State) -> dict[str, str]:
    keys: dict[str, str] = {}
    for d in pl.live_decisions(state.folded.decisions):
        if d.get("action") == "dismiss" and d.get("basis") == "owner" and d.get("name_full_key"):
            keys[d["name_full_key"]] = d["reason"]
    return keys


def plan_apply_known(root: Path, by: str, ts: str | None = None) -> list[dict]:
    """Repeat what the owner has already answered: a learned alias attaches, a name
    they called nobody is dismissed again. An alias gives way to the person whose
    name this is, and settles nothing where the name is a question (`ask`) or the
    mention was flagged as a namesake. A name that merely fits one person is not
    an answer of the owner and stays open."""
    state = load_state(root)
    keys = live_dismissal_keys(state)
    resolve = successor_resolver(root)
    people = person_records(root, state)
    times = decision_times(root, ts)
    decisions: list[dict] = []
    with Stage(root) as stage:
        order = sorted(state.by_cid, key=lambda c: (state.first(c).get("captured_at") or "", c))
        for cid in order:
            cstate = state.candidate_state(cid)
            if cstate.state != "OPEN":
                continue
            first, surname, _ = pl.occurrence_name(state.first(cid))
            if not surname:
                continue
            if pl.is_question(people, state.by_cid[cid]):
                continue
            known = pl.recognize(people, state.first(cid)["name_display"], surname, keys)
            if len(known["exact"]) == 1 and not flagged_namesake(state, cid):
                [pid] = known["exact"]
                [record] = [p for p in people if p.id == pid]
                if pl.match_name(*pl.whole_name(state.first(cid)), record).by_alias and may_be(state, resolve, cid, pid):
                    ts = next(times)
                    edits, dropped = link_edits(stage, state, cid, pid, "alias",
                                                state.row(pid).cells.get("Name", ""), ts)
                    decisions.append(make_decision("attach", cid, pid, "alias", by, ts, edits,
                                                   **dropped_field(dropped)))
                    continue
            if known["dismissed_repeat"] and not pl.taken_back(cstate, None, resolve):
                reason = next(r for key, r in keys.items() if pl.is_dismissed(first, surname, [key]))
                decisions += plan_dismiss(root, [cid], reason, by, basis="repeat", ts=next(times),
                                          stage=stage, state=state)
    return decisions


def flagged_namesake(state: State, cid: str) -> bool:
    return any((o.get("flags") or {}).get("namesake_suspect") for o in state.by_cid[cid])


def cmd_apply_known(args) -> dict:
    root = Path(args.root)
    require_lock(root, args.lock, getattr(args, "lock_token", None))
    snapshot = journal_snapshot(root)
    decisions = plan_apply_known(root, args.by)
    if decisions:
        commit(root, decisions, snapshot)
    attached, skipped = attach_judged(root, args.by)
    out = {"decisions": [d["decision_id"] for d in decisions + attached]}
    if skipped:
        out["skipped"] = skipped
    return out


def attach_judged(root: Path, by: str) -> tuple[list[dict], list[dict]]:
    """Under `attach_context: auto`, attach the open mentions M1 has already said
    `same` about — `/minder:mem:process` when it captured them, or a `judge` —
    where no text rules the person out and nobody took the answer back. A
    proposal of the conversion is nobody's judgment and is left for one, and a
    name that is a question (`people_lib.is_question`) for the owner.

    Each mention stands alone: a note the answer cannot be written into keeps
    its own mention open and holds up no other."""
    if pl.load_policy(root)[0]["attach_context"] != "auto":
        return [], []
    state = load_state(root)
    resolve = successor_resolver(root)
    people = person_records(root, state)
    done: list[dict] = []
    skipped: list[dict] = []
    for cid in sorted(state.by_cid):
        cstate = state.candidate_state(cid)
        if cstate.state != "OPEN" or cstate.proposal_basis != "context":
            continue
        pid = live_person(state, resolve, cstate.proposal)
        if pid is None or not may_be(state, resolve, cid, pid) or pl.is_question(people, state.by_cid[cid], pid):
            continue
        try:
            snapshot = journal_snapshot(root)
            decisions = plan_attach(root, [cid], pid, "context", by, cstate.proposal_evidence)
            commit(root, decisions, snapshot, count=False)
            done += decisions
        except CoreError as exc:
            if exc.exit_code == EXIT_STATE:
                raise
            skipped.append({"candidate": cid, "person": pid, "error": exc.code})
    if done:
        recount(root)
    return done, skipped


def live_person(state: State, resolve, pid: str | None) -> str | None:
    """The registry row `pid` stands for today, through later merges."""
    if pid is None:
        return None
    try:
        pid = resolve(pid)
    except pl.PeopleError:
        return None
    return pid if state.row(pid) is not None else None


def may_be(state: State, resolve, cid: str, pid: str) -> bool:
    """Neither the text nor the owner has already ruled `pid` out for `cid`."""
    return (not any(pid in (o.get("exclude_ids") or []) for o in state.by_cid[cid])
            and not pl.taken_back(state.candidate_state(cid), pid, resolve))


# ---------------------------------------------------------------------------
# forget (§12.4)
# ---------------------------------------------------------------------------

GATE_SCRIPT = Path(__file__).resolve().parent / "identity_gate.py"
_CANDIDATE_MARKER = r"(?:<!--cand:[^\s<>]+?-->)?"
_MARKER_CAPTURE = r"(?:<!--cand:([^\s<>]+?)-->)?"
_INLINE_CODE_SPLIT_RE = re.compile(r"(`[^`\n]*`)")


def _unlink_segment(segment: str, pid: str, name: str, spans: dict[str, str] | None = None) -> str:
    ident = r"(?:[^\]|#\n]*/)?" + re.escape(pid)
    segment = re.sub(r"\*\*\[\[" + ident + r"\\?\|([^\]\n]+)\]\]\*\*" + _CANDIDATE_MARKER,
                     lambda m: f"**{m.group(1)}**", segment)
    # П3 holds no label: linking replaced the owner's word with the id, so the
    # word comes back from the edit that replaced it (§5.3). The registry name
    # is the last resort — for a form the owner wrote with an id themselves.
    segment = re.sub(r"\*\*@" + re.escape(pid) + r"\*\*" + _MARKER_CAPTURE,
                     lambda m: f"**@{(spans or {}).get(m.group(1) or '', name)}**", segment)
    segment = re.sub(r"\[\[" + ident + r"\\?\|([^\]\n]+)\]\]" + _CANDIDATE_MARKER,
                     lambda m: m.group(1), segment)
    segment = re.sub(r"\[\[" + ident + r"\]\]" + _CANDIDATE_MARKER, lambda m: name, segment)
    return segment


def unlink_line(line: str, pid: str, name: str, spans: dict[str, str] | None = None) -> str:
    """A line with every link to `pid` reduced to its label, to the word the
    owner wrote (§5.3, П3) or — failing both — to the registry name (§12.4 step
    2); inline code is left as written."""
    parts = _INLINE_CODE_SPLIT_RE.split(line)
    return "".join(part if i % 2 else _unlink_segment(part, pid, name, spans)
                   for i, part in enumerate(parts))


_ASSIGNEE_SPAN_RE = re.compile(r"\*\*@([^*\n]+)\*\*")


def assignee_spans(state: "State", pid: str, rel: str) -> dict[str, str]:
    """Per candidate, the word the owner had written where the assignee form now
    carries an id — read from the very edit that replaced it."""
    out: dict[str, str] = {}
    for d in pl.live_decisions(state.folded.decisions):
        if d.get("target") != pid or d.get("action") not in ("attach", "create"):
            continue
        cid = d.get("candidate_id")
        for edit in d.get("edits") or []:
            if edit.get("kind") != "body" or edit.get("path") != rel:
                continue
            if f"**@{pid}**" not in (edit.get("after") or ""):
                continue
            m = _ASSIGNEE_SPAN_RE.search(edit.get("before") or "")
            if m and cid:
                out[cid] = m.group(1)
    return out


def _git_head(root: Path) -> str | None:
    try:
        proc = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                              capture_output=True, text=True, encoding="utf-8")
    except (OSError, ValueError):
        return None
    return (proc.stdout.strip() or None) if proc.returncode == 0 else None


def forget_edits(root: Path, state: State, pid: str, reason: str, date: str) -> list[dict]:
    """Every edit of §12.4 steps 2–4, computed on the base as it stands."""
    import identity_audit as ia

    row = state.row(pid)
    name = row.cells.get("Name", "").strip() or pid
    profile = profile_rel(pid)
    edits: list[dict] = []
    files, _ = ia.walk_base(root)
    for item in files:
        rel = item.rel
        if item.rule.surface_class != ia.CLASS_LIVE or rel in (profile, pl.REGISTRY_REL):
            continue
        text = pl._safe_text(root, rel)
        if text is None:
            continue
        lines = text.split("\n")
        split = pl._split_frontmatter(text)
        fenced = pl.fenced_lines(lines)
        spans = assignee_spans(state, pid, rel)
        replaced: dict[str, str] = {}
        for i in range(len(split[0]) if split else 0, len(lines)):
            if not fenced[i]:
                after = unlink_line(lines[i], pid, name, spans)
                if after != lines[i]:
                    replaced.setdefault(lines[i], after)
        for before, after in replaced.items():
            edit = {"kind": "body", "path": rel, "before": before, "after": after, "count": 0}
            edit["count"] = pl.body_count(text, edit)
            edits.append(edit)
        for field_name, item_value in (("people", pid), ("tags", f"person/{pid}")):
            if item_value in pl._safe_items(text, field_name):
                edits.append({"kind": "fm-remove", "path": rel, "field": field_name, "item": item_value,
                              "field_lines_before": pl.fm_field_lines(text, field_name)})
    edits.append({"kind": "row-move", "id": pid, "from_section": row.section, "from_cells": dict(row.cells),
                  "to_section": "## Removed",
                  "to_cells": {"Old ID": pid, "Kind": "forget", "Successor": "", "Date": date,
                               "Reason": reason.replace("|", "\\|")}})
    path = root / profile
    if path.is_file():
        edits.append({"kind": "profile-delete", "path": profile,
                      "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "git_ref": _git_head(root)})
    return edits


def run_identity_gate(root: Path, pid: str, record: bool) -> tuple[int, dict]:
    argv = [sys.executable, str(GATE_SCRIPT), "--identity", pid, "--root", str(root)]
    if not record:
        argv.append("--no-record")
    proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8")
    lines = proc.stdout.strip().splitlines()
    try:
        verdict = json.loads(lines[-1]) if lines else {}
    except json.JSONDecodeError:
        verdict = {}
    if not isinstance(verdict, dict) or not verdict:
        verdict = {"identity": pid, "exit_code": proc.returncode, "error": (proc.stderr or "").strip()[:400]}
    return proc.returncode, verdict


def plan_forget(root: Path, pid: str, reason: str, ts: str | None = None) -> list[dict]:
    """The summary `forget` and one `forget` per candidate linked to `pid`, after
    the edits are proven on a copy of the base by the identity gate (§12.4 1–5)."""
    from _common import owner_identity

    if pid == owner_identity(root):
        raise CoreError("E_OWNER", f"{pid} is the owner of this base and cannot be forgotten")
    state = load_state(root)
    if state.row(pid) is None:
        raise CoreError("E_PERSON_NOT_LIVE", f"{pid} is not a live person in the registry")
    ts = ts or utc_now()
    edits = forget_edits(root, state, pid, reason, ts[:10])
    scratch = Path(tempfile.mkdtemp(prefix="people-forget-"))
    try:
        copy = scratch / "base"
        shutil.copytree(root, copy, ignore=shutil.ignore_patterns(".git"))
        for edit in edits:
            try:
                pl.apply_edit(copy, edit)
            except pl.EditDrift as exc:
                raise CoreError("E_EDIT_DRIFT", str(exc), **exc.details) from exc
        code, gate = run_identity_gate(copy, pid, record=False)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    if code != 0:
        raise CoreError("E_RESIDUE", f"references to {pid} remain after the forget edits; nothing was written",
                        gate=gate)
    resolve = pl.successor_resolver(root)
    decisions = [make_decision("forget", None, pid, "owner", "resolve", ts, edits, gate=gate)]
    for cid in sorted(state.by_cid):
        cstate = state.candidate_state(cid)
        if cstate.state == "ATTACHED" and pl._same_person(cstate.pid, pid, resolve):
            decisions.append(make_decision("forget", cid, pid, "owner", "resolve", ts, []))
    return decisions


def cmd_forget(args) -> dict:
    root = Path(args.root)
    require_lock(root, args.lock, getattr(args, "lock_token", None))
    snapshot = journal_snapshot(root)
    decisions = plan_forget(root, args.person, args.reason)
    commit(root, decisions, snapshot)
    _, gate = run_identity_gate(root, args.person, record=True)
    return {"decisions": [d["decision_id"] for d in decisions], "gate": gate,
            "derived_pending": derived_pending(root, args.person)}


def derived_pending(root: Path, pid: str) -> list[str]:
    """Files that still name the person and are rebuilt rather than edited.

    `forget` never writes into a derived surface — the next regeneration would
    undo the edit anyway — so the task list can still carry someone the owner
    was told is gone. Saying which files those are is the difference between a
    rebuild that is pending and one nobody knows about."""
    import identity_audit as ia  # lazy: the audit imports this module's siblings

    result = ia.audit(root, specs=(ia.PEOPLE_SPEC,), identity=pid)
    out = {f["path"] for identity in result.get("identities", [])
           for f in identity.get("findings", [])
           if f.get("surface_class") == ia.CLASS_DERIVED}
    return sorted(out)


# ---------------------------------------------------------------------------
# match (§9.2)
# ---------------------------------------------------------------------------

def match_clusters(root: Path, person: str | None = None, name_display: str | None = None) -> dict:
    """Open clusters, new or historical, that may be `person` (or the written
    name): a learned alias of the person, else a first name that may be the same."""
    state = load_state(root)
    aliases: set[str] = set()
    if person is not None:
        row = state.row(person)
        if row is None:
            raise CoreError("E_PERSON_NOT_LIVE", f"{person} is not a live person in the registry")
        first = (row.cells.get("Name", "").split() or [""])[0]
        aliases = {pl._norm_words(a) for a in pl._safe_items(profile_text(root, person) or "", "aliases")}
    else:
        tokens = (name_display or "").split()
        if not tokens:
            raise CoreError("E_SCHEMA", "match needs --person or a non-empty --name-display")
        first = tokens[0]
    clusters = []
    for anchor, view in open_clusters(state).items():
        written = []
        for occ in view.occurrences:
            _, _, full = pl.occurrence_name(occ)
            written.append((occ.get("name_display") or "", full))
        if aliases and any(pl._norm_words(full or display) in aliases for display, full in written):
            reason = "alias"
        elif any(display.split() and pl.share_key(display.split()[0], first) for display, _ in written):
            reason = "first_key"
        else:
            continue
        clusters.append({"anchor": anchor, "candidates": list(view.members), "reason": reason})
    return {"clusters": clusters}


def cmd_match(args) -> dict:
    return match_clusters(Path(args.root), args.person, args.name_display)


# ---------------------------------------------------------------------------
# place-markers (§9.2, §8.1 C.2 step 8, §16.2 B3)
# ---------------------------------------------------------------------------

VERDICTS = ("this", "other", "unknown")


def occupied_spans(state: State, text: str, candidate: str) -> list[tuple[int, int]]:
    """The text of names other candidates' markers already close: a mention of
    `candidate` never goes inside one (§19.3 acceptance)."""
    spans: list[tuple[int, int]] = []
    for other in sorted({m.group(1) for m in pl.MARKER_RE.finditer(text)} - {candidate}):
        occ = state.first(other) if other in state.by_cid else None
        if occ is None:
            continue
        spans += [(form.start, form.end) for form in pl.marker_forms(text, other, occ["name_display"])]
    return spans


def placeable_matches(state: State, text: str, candidate: str) -> dict[int, int]:
    """`{start: end}` of the allowed matches of `candidate`'s name outside other
    candidates' marked names."""
    occupied = occupied_spans(state, text, candidate)
    return {start: end for start, end in pl.allowed_name_matches(text, state.first(candidate)["name_display"])
            if not pl._overlaps(start, end, occupied)}


def place_markers_op(root: Path, doc, state: State | None = None) -> dict:
    """Markers at the `this` offsets; the pending link for every entry. No
    decision: a marker is not a decision. Every entry is checked before any
    file is written."""
    def well_formed(entry) -> bool:
        return (isinstance(entry, dict) and isinstance(entry.get("candidate_id"), str)
                and isinstance(entry.get("path"), str) and isinstance(entry.get("marks"), list)
                and all(isinstance(m, dict) and isinstance(m.get("offset"), int)
                        and not isinstance(m.get("offset"), bool) and m.get("verdict") in VERDICTS
                        for m in entry["marks"]))

    if not isinstance(doc, list) or not all(well_formed(e) for e in doc):
        raise CoreError("E_SCHEMA", 'place-markers input: [{"candidate_id", "path", '
                                    '"marks": [{"offset": int, "verdict": "this"|"other"|"unknown"}]}]')
    state = state or load_state(root)
    originals: dict[str, str] = {}
    insertions: dict[str, dict[int, str]] = {}
    pending: dict[str, list[str]] = {}
    for entry in doc:
        cid, rel = entry["candidate_id"], entry["path"]
        if cid not in state.by_cid:
            raise CoreError("E_UNKNOWN_CANDIDATE", f"{cid} is not in the occurrence buffer")
        if state.candidate_state(cid).state != "OPEN":
            raise CoreError("E_NOT_OPEN", f"{cid} is {state.candidate_state(cid).state}")
        if rel not in state.files(cid):
            raise CoreError("E_SCHEMA", f"{rel} is not a file of {cid}")
        if rel not in originals:
            text = pl._safe_text(root, rel)
            if text is None:
                raise CoreError("E_SURFACE_MISSING", f"{rel} (a file of {cid}) does not exist")
            originals[rel] = text
        text = originals[rel]
        matches = placeable_matches(state, text, cid)
        bad = sorted({m["offset"] for m in entry["marks"] if m["offset"] not in matches})
        if bad:
            raise CoreError("E_OFFSET_INVALID", f"not the start of an allowed name match in {rel}", offsets=bad)
        for m in entry["marks"]:
            if m["verdict"] == "this":
                point = pl._open_insert_point(text, m["offset"], matches[m["offset"]])
                if not pl.MARKER_RE.match(text, point):
                    insertions.setdefault(rel, {})[point] = cid
        pending.setdefault(rel, []).append(cid)
    placed = 0
    for rel, text in originals.items():
        new = text
        for point, cid in sorted(insertions.get(rel, {}).items(), reverse=True):
            new = new[:point] + pl.marker(cid) + new[point:]
            placed += 1
        for cid in pending[rel]:
            if cid not in pl._safe_items(new, "people_pending"):
                new = pl.fm_add(new, "people_pending", cid)
        if new != text:
            pl._write_text(root / rel, new)
    return {"placed": placed}


def cmd_place_markers(args) -> dict:
    root = Path(args.root)
    require_lock(root, args.lock, getattr(args, "lock_token", None))
    return place_markers_op(root, _load_json_file(args.json_file))


# ---------------------------------------------------------------------------
# fix-people-values (§16.2 B5)
# ---------------------------------------------------------------------------

_VALUE_WITH_TEXT_RE = re.compile(r"^([a-z0-9][a-z0-9_-]*)\s+\(.*\)\s*$")
_PLACEHOLDER_SUFFIX_RE = re.compile(r"-(?:new|unknown)$", re.IGNORECASE)


def historical_name(value: str) -> str:
    """The written name a registry-less `people:` value stands for: without its
    `-NEW`/`-unknown` suffix, hyphens read as spaces."""
    display = _PLACEHOLDER_SUFFIX_RE.sub("", value).replace("-", " ").strip()
    return display or value


def unknown_people_values(text: str, known) -> list[str]:
    """`people:` values that name somebody the registry does not know. A value
    without a letter (an empty item, a dash) names nobody and is no work."""
    return [v for v in pl._safe_items(text, "people") if v not in known and re.search(r"[^\W\d_]", v)]


def carries_person_id(value: str, registry) -> str | None:
    """The live person's id a `people:` value starts with, when text follows it."""
    m = _VALUE_WITH_TEXT_RE.match(value)
    entry = registry.get(m.group(1)) if m else None
    return m.group(1) if entry is not None and entry.category == "person" else None


def note_date(rel: str, text: str) -> str | None:
    """The day a note belongs to: `created`, else the date its file name starts
    with, else `modified`."""
    m = re.match(r"(\d{4})-?(\d{2})-?(\d{2})(?!\d)", Path(rel).name)
    for value in (pl._frontmatter_created(text), "-".join(m.groups()) if m else None,
                  (pl.fm_scalar(text, "modified") or "")[:10]):
        try:
            if value and pl._DATE_RE.match(value) and datetime.date.fromisoformat(value):
                return value
        except ValueError:
            continue
    return None


def fix_people_values(root: Path) -> dict:
    """`undated` names the notes whose values stay as written: nothing in them
    says when, so no occurrence can be made of them."""
    from _common import owner_identity, parse_people_registry

    registry = parse_people_registry(root)
    owner = owner_identity(root)
    state = load_state(root)
    taken = set(state.by_cid)
    fixed = occurrences = 0
    undated: list[str] = []
    for rel in pl._corpus_files(root):
        text = pl._safe_text(root, rel)
        if text is None:
            continue
        wrong = unknown_people_values(text, {*registry, owner})
        if not wrong:
            continue
        new = text
        for value in wrong:
            pid = carries_person_id(value, registry)
            if pid:
                new = pl.fm_remove(new, "people", value)
                if pid not in pl._safe_items(new, "people"):
                    new = pl.fm_add(new, "people", pid)
                fixed += 1
                continue
            note_id, _, _ = note_meta(rel, new)
            created = note_date(rel, new)
            if not created:
                if rel not in undated:
                    undated.append(rel)
                continue
            display = historical_name(value)
            ordinal = 1
            cid = pl.candidate_id(note_id, created, display, ordinal)
            while cid in taken:
                ordinal += 1
                cid = pl.candidate_id(note_id, created, display, ordinal)
            taken.add(cid)
            occ = {
                "schema": 2, "candidate_id": cid,
                "record_id": note_id if pl.fm_scalar(new, "layer") == "record" else None,
                "record_date": created, "source": None, "files": [rel],
                "name_written": value, "name_display": display, "surname_display": None,
                "quote": "", "quote_origin": "none", "role_hint": None, "org_hint": None,
                "domain": None, "related_people": [], "suggested_ids": [], "proposed_id": None,
                "proposal_evidence": None, "exclude_ids": [],
                "flags": {name: False for name in pl.FLAG_NAMES},
                "captured_at": utc_now(), "captured_by": "backfill", "legacy_sha1": None,
            }
            errors = pl.validate_occurrence(occ)
            if errors:
                raise CoreError("E_SCHEMA", f"{rel}: {'; '.join(errors)}")
            # The surface first: an occurrence whose note carries no pending is a
            # question the owner cannot answer, while a pending whose occurrence
            # never arrived is a stale line `check` names and clears.
            new = pl.fm_remove(new, "people", value)
            new = pl.fm_add(new, "people_pending", cid)
            pl._write_text(root / rel, new)
            pl.append_jsonl(root / pl.BUFFER_REL, occ)
            occurrences += 1
        if new != text:
            pl._write_text(root / rel, new)
    return {"fixed": fixed, "occurrences": occurrences, "undated": undated}


def cmd_fix_people_values(args) -> dict:
    root = Path(args.root)
    require_lock(root, args.lock, getattr(args, "lock_token", None))
    return fix_people_values(root)


# ---------------------------------------------------------------------------
# render-queue (§5.9, §12.3)
# ---------------------------------------------------------------------------

QUEUE_REL = "_system/state/CLARIFICATIONS.md"
ARCHIVE_REL = "_system/state/CLARIFICATIONS_ARCHIVE.md"
OPEN_ITEMS = "## Open Items"
RESOLVED_ITEMS = "## Resolved Items"
CLUSTER_TYPE = "person-cluster"
SUGGESTED_ACTIONS = ("person-create", "person-attach", "person-dismiss", "person-split")
_COUNTED_HEADER_RE = re.compile(r"^(## .*?) \((\d+) items? — .*\)\s*$")
_FIELD_RE = re.compile(r"^\*\*([A-Za-z -]+):\*\* ?(.*)$")
_SENTENCE_RE = re.compile(r"^\s*(.+?[.!?…])(?=\s|$)", re.DOTALL)


def first_sentence(quote: str) -> str:
    m = _SENTENCE_RE.match(quote or "")
    return m.group(1).strip() if m else (quote or "").strip()


NO_NAME_MARK = "имени во фрагменте нет"


def _sentences(quote: str) -> list[str]:
    rest, out = (quote or "").strip(), []
    while rest:
        piece = first_sentence(rest)
        if not piece:
            break
        out.append(piece)
        rest = rest[rest.index(piece) + len(piece):].strip()
    return out


def spoken_name_patterns(display: str) -> list:
    """For SHOWING a fragment: is the name spoken here at all. The name as
    written and, separately, the first name alone — a quote that says «Саша»
    names the person the owner is reading about."""
    display = (display or "").strip()
    if not display:
        return []
    out = [pl.name_pattern(display)]
    first = display.split()[0]
    if first != display:
        out.append(pl.name_pattern(first))
    return out


def identifying_name_pattern(display: str):
    """For the GATE: can the owner check that this quote is about THIS person.

    A different question from the one above, and deliberately a different
    function: one first name covers dozens of people, so for a cluster the base
    knows by surname a bare «Саша» settles nothing. Joined into one helper they
    drift back together, and the gate weakens without a word being changed."""
    display = (display or "").strip()
    return pl.name_pattern(display) if display else None


def _unquoted(text: str) -> str:
    """A quote the producer already wrapped in guillemets is not wrapped twice."""
    text = (text or "").strip()
    while len(text) > 1 and text[0] == "«" and text[-1] == "»":
        text = text[1:-1].strip()
    return text


def fragment(quote: str, display: str) -> tuple[str, bool]:
    """What the owner is shown of a quote, and whether it carries the name.

    The sentence with the name is what lets them answer; a first sentence
    without it lets them answer nothing. When no sentence carries the name, the
    whole quote goes in marked, because a short nameless piece is worth less
    than the surrounding conversation."""
    quote = _unquoted(quote)
    if not quote:
        return "", False
    patterns = spoken_name_patterns(display)
    for pattern in patterns:
        for piece in _sentences(quote):
            if pattern.search(piece):
                return piece, True
        if pattern.search(quote):
            return quote, True
    return quote, False


def cluster_can_be_checked(view: "ClusterView") -> bool:
    """Whether any quote of the cluster names this person as the owner would
    have to verify them — the thing a dismissal of a one-off mention is judged
    against (SDD §5.9). Not the same as showing a fragment: see
    `identifying_name_pattern`."""
    pattern = identifying_name_pattern(view.display)
    return bool(pattern) and any(pattern.search(o.get("quote") or "") for o in view.occurrences)


@dataclass
class ClusterView:
    anchor: str
    members: list[str]
    occurrences: list[dict]

    @property
    def display(self) -> str:
        return self.occurrences_of(self.anchor)[0]["name_display"]

    def occurrences_of(self, cid: str) -> list[dict]:
        return [o for o in self.occurrences if o["candidate_id"] == cid]


def open_clusters(state: State) -> dict[str, ClusterView]:
    folded = state.folded
    key = lambda c: (folded.first_captured.get(c, "9999"), c)  # noqa: E731
    out: dict[str, ClusterView] = {}
    for cluster in folded.clusters():
        members = sorted((c for c in cluster if c in state.by_cid
                          and state.candidate_state(c).state == "OPEN"), key=key)
        if not members:
            continue
        occurrences = sorted((o for c in members for o in state.by_cid[c]),
                             key=lambda o: (o.get("record_date") or "", o.get("captured_at") or "",
                                            o["candidate_id"]))
        out[members[0]] = ClusterView(members[0], members, occurrences)
    return out


def mention_lines(view: ClusterView) -> list[str]:
    lines = []
    for occ in view.occurrences:
        note_id = occ.get("record_id") or (Path(occ["files"][0]).stem if occ.get("files") else None)
        where = f"[[{note_id}]]" if note_id else (occ.get("source") or "unknown")
        shown, named = fragment(occ.get("quote", ""), view.display)
        mark = "" if named or not shown else f"{NO_NAME_MARK} — "
        lines.append(f"- {where} ({occ['record_date']}) — {mark}«{shown}»")
    return lines


_DISMISS_WORDS = {"not_person": "это не человек", "one_off": "разовое упоминание"}


def prior_answer(state: State, view: ClusterView) -> str:
    """The owner's last answer about this bare name (SDD §12.3).

    Only a bare name gets one. For a cluster the base knows by surname the same
    first name belongs to someone else, and their answer about that someone is
    not a precedent here — it reads as one, which is worse than silence."""
    if any(o.get("surname_display") for o in view.occurrences):
        return "none"
    fk = pl.first_key((view.display or "").split()[0]) if view.display else ""
    best = None
    for d in pl.live_decisions(state.folded.decisions):
        cid = d.get("candidate_id")
        if (cid is None or cid in view.members or d.get("basis") != "owner"
                or d.get("action") not in ("attach", "create", "dismiss") or cid not in state.by_cid):
            continue
        name = state.first(cid).get("name_display") or ""
        if not name or pl.first_key(name.split()[0]) != fk:
            continue
        if best is None or d["ts"] >= best["ts"]:  # live_decisions keeps file order on equal ts
            best = d
    if best is None:
        return "none"
    if best["action"] == "dismiss":
        # A dismissal has no target, and its reason is a key of ours: the line
        # the owner reads carries neither.
        words = _DISMISS_WORDS.get(best.get("reason") or "", "без причины")
        return f"«{best['ts'][:10]}: отклонил — {words}»"
    return f"«{best['ts'][:10]}: {best['action']} → {best.get('target')}»"


def item_lines(date: str, view: ClusterView, texts: dict, prior: str) -> list[str]:
    dates = [o["record_date"] for o in view.occurrences]
    bullet = lambda items: [f"- {x}" for x in items] or ["- none"]  # noqa: E731
    fragments = len(view.occurrences)
    return ([f"### {date} — {CLUSTER_TYPE}: «{view.display}» — {fragments} "
             f"{'fragment' if fragments == 1 else 'fragments'}, "
             f"{min(dates)} → {max(dates)}", "",
             f"**Type:** {CLUSTER_TYPE}", f"**Subject:** {view.anchor}",
             "**Source:** people-resolutions.jsonl", f"**Candidates:** {', '.join(view.members)}",
             f"**Suggested action:** {texts['suggested_action']}", "**Confidence tier:** surfaced",
             "**Applied:** no"]
            # The session that answers the item reads the queue file, not the run
            # that wrote it: the reason the gate was judged on travels with the item.
            + ([f"**Dismiss reason:** {texts['dismiss_reason']}"]
               if texts["suggested_action"] == "person-dismiss" else [])
            + [f"**Proposal:** {texts['proposal']}", f"**Prior answer:** {prior}", "",
             "**Evidence:**"] + bullet(texts["evidence"]) + ["", "**Competitors:**"]
            + bullet(texts["competitors"]) + ["", "**Mentions:**"] + mention_lines(view)
            + ["", f"**Context:** {texts['context']}"])


def _carried_field(line: str) -> str | None:
    m = _FIELD_RE.match(line)
    return m.group(1) if m else None


def _with_carried_fields(lines: list[str], old: "QueueItem") -> list[str]:
    """An item is rebuilt whole on every rewrite, so a field another skill wrote
    into it — `Last reviewed`, saying the owner has already been through part of
    the cluster — would leave with the old text and take the only trace of that
    reading with it."""
    ours = {_carried_field(line) for line in lines}
    carried = [line for line in old.lines
               if _carried_field(line) and _carried_field(line) not in ours]
    if not carried:
        return lines
    at = max(i for i, line in enumerate(lines) if _carried_field(line)) + 1
    return lines[:at] + carried + lines[at:]


def _check_dismissal(anchor: str, texts: dict, view: "ClusterView") -> None:
    """A dismissal of a one-off mention needs a fragment that shows the name.

    Without one the queue would ask a plausible question — «shall I drop this
    person?» — about a person our own record failed to capture, and an owner who
    answers yes erases them with no way back. «Not a person» judges the name
    itself, so it needs no fragment and always passes (SDD §5.9)."""
    if texts["suggested_action"] != "person-dismiss":
        return
    if texts["dismiss_reason"] == "not_person":
        return
    if cluster_can_be_checked(view):
        return
    raise CoreError("E_DISMISS_UNVERIFIABLE",
                    f"{anchor}: no quote of this cluster carries the name, so a one-off "
                    "dismissal cannot be proposed — offer to open the record instead")


def _check_namesakes(root: Path, state: State, anchor: str, texts: dict, view: "ClusterView") -> None:
    """The text names, by surname or registry id, everybody of `same_record`
    who has a surname, one with letters in it: an owner who is not told of the other one answers about the
    wrong person."""
    said = " ".join([texts["proposal"], texts["context"], *texts["evidence"], *texts["competitors"]])
    words = [part for m in pl.TEXT_WORD_RE.finditer(said) for part in {m.group(0), *m.group(0).split("-")}]
    ids = set(re.findall(pl._PID_CHARS, said))
    left_out = [o["name"] for o in same_record(root, state, view)
                if any(ch.isalpha() for ch in o.get("surname") or "") and o.get("id") not in ids and not any(pl.writes_surname(word, o["surname"]) for word in words)]
    if left_out:
        raise CoreError("E_TEXT_NAMESAKE", f"{anchor}: the same record holds others of this first name, and the "
                                           "text does not name them", namesakes=left_out)


def _validate_texts(anchor: str, texts) -> dict:
    ok = (isinstance(texts, dict) and texts.get("suggested_action") in SUGGESTED_ACTIONS
          and isinstance(texts.get("proposal"), str) and texts["proposal"].strip()
          and isinstance(texts.get("evidence"), list) and all(isinstance(x, str) for x in texts["evidence"])
          and isinstance(texts.get("competitors"), list) and all(isinstance(x, str) for x in texts["competitors"])
          and isinstance(texts.get("context"), str) and texts["context"].strip())
    if not ok:
        raise CoreError("E_SCHEMA", f"texts for {anchor}: suggested_action one of {SUGGESTED_ACTIONS}, "
                                    "non-empty proposal and context, lists of evidence and competitors")
    # The reason a person is dropped is a field, never a word inside the sentence
    # the owner reads (SDD §5.9).
    dismissal = texts["suggested_action"] == "person-dismiss"
    reason = texts.get("dismiss_reason")
    if dismissal and reason not in pl.DISMISS_REASONS:
        raise CoreError("E_SCHEMA", f"texts for {anchor}: person-dismiss carries "
                                    f"dismiss_reason, one of {pl.DISMISS_REASONS}")
    if not dismissal and reason is not None:
        raise CoreError("E_SCHEMA", f"texts for {anchor}: dismiss_reason belongs to "
                                    "person-dismiss and to nothing else")
    return texts


@dataclass
class QueueItem:
    lines: list[str]

    def field(self, name: str) -> str | None:
        for line in self.lines:
            m = _FIELD_RE.match(line)
            if m and m.group(1) == name:
                return m.group(2)
        return None

    def mentions(self) -> list[str]:
        out, inside = [], False
        for line in self.lines:
            if line == "**Mentions:**":
                inside = True
                continue
            if inside:
                if not line.startswith("- "):
                    break
                out.append(line)
        return out


_CLUSTER_HEADER_RE = re.compile(rf"^### .* — {CLUSTER_TYPE}: ")


@dataclass
class ClusterRange:
    """A person-cluster item the core owns: from its `###` line to the first
    following `---` inclusive (§5.9 «Границы пункта»). An item with no `---`
    before its group ends runs to its group's last non-blank line."""
    start: int
    end: int          # exclusive
    closed: bool      # ends with its own `---`
    item: QueueItem


@dataclass
class QueueGroup:
    header_index: int
    end: int          # exclusive: the next group heading or the end of the file
    clusters: list[ClusterRange]


def _core(lines: list[str]) -> list[str]:
    end = len(lines)
    while end > 0 and lines[end - 1].strip() in ("", "---"):
        end -= 1
    return lines[:end]


def parse_queue(lines: list[str]) -> tuple[int | None, list[QueueGroup]]:
    """The `## Open Items` line and the groups under it. Only person-cluster
    items are parsed; every other line of a group is left as it is."""
    open_at = next((i for i, line in enumerate(lines) if line.strip() == OPEN_ITEMS), None)
    if open_at is None:
        return None, []
    heads = [i for i in range(open_at + 1, len(lines)) if lines[i].startswith("## ")]
    groups: list[QueueGroup] = []
    for n, head in enumerate(heads):
        end = heads[n + 1] if n + 1 < len(heads) else len(lines)
        clusters: list[ClusterRange] = []
        i = head + 1
        while i < end:
            if not _CLUSTER_HEADER_RE.match(lines[i]):
                i += 1
                continue
            close = next((k for k in range(i + 1, end) if lines[k].strip() == "---"), None)
            if close is None:
                last = end
                while last > i + 1 and lines[last - 1].strip() == "":
                    last -= 1
                clusters.append(ClusterRange(i, last, False, QueueItem(_core(lines[i:last]))))
                i = last
            else:
                clusters.append(ClusterRange(i, close + 1, True, QueueItem(_core(lines[i:close]))))
                i = close + 1
        groups.append(QueueGroup(head, end, clusters))
    return open_at, groups


def _counted_header(group_lines: list[str]) -> str:
    """The group heading with its counter recomputed from the `**Type:**` lines
    of the group; a heading without a counter stays as written."""
    header = group_lines[0]
    m = _COUNTED_HEADER_RE.match(header)
    if not m:
        return header
    order: list[str] = []
    counts: dict[str, int] = {}
    for line in group_lines[1:]:
        field_match = _FIELD_RE.match(line)
        if field_match and field_match.group(1) == "Type":
            kind = field_match.group(2).strip()
            if kind not in counts:
                order.append(kind)
            counts[kind] = counts.get(kind, 0) + 1
    n = sum(counts.values())
    return (f"{m.group(1)} ({n} item{'s' if n != 1 else ''} — "
            + ", ".join(f"{counts[k]} {k}" for k in order) + ")")


def _item_block(item: list[str]) -> list[str]:
    return [""] + item + ["", "---"]


def archive_block(item: QueueItem, subject: str, action: str, rationale: str) -> list[str]:
    return [item.lines[0], "", f"**Type:** {CLUSTER_TYPE}", f"**Subject:** {subject}", "**Applied:** yes",
            f"**Resolution-action:** {action}", f"**Rationale:** {rationale}", "", "---", ""]


def _rationale(decision: dict | None) -> str:
    if decision is None:
        return "owner decision"
    if decision.get("policy") == "auto":
        return f"auto: basis {decision.get('basis')} by {decision.get('by')}"
    return "owner decision"


def resolution_of(state: State, subject: str) -> dict | None:
    """The decision that gave `subject` its state when that state is not `OPEN`
    (§5.9); for a forgotten subject, the summary `forget`."""
    if subject not in state.by_cid:
        return None
    cstate = state.candidate_state(subject)
    if cstate.state == "OPEN" or cstate.terminal is None:
        return None
    if cstate.state != "FORGOTTEN":
        return cstate.terminal
    for d in reversed(state.folded.decisions):
        if d.get("action") == "forget" and d.get("candidate_id") is None and d.get("target") == cstate.pid:
            return d
    return None


def item_outdated(item: QueueItem, view: ClusterView, prior: str) -> bool:
    """Whether an open item no longer says what the state says."""
    return (item.field("Candidates") != ", ".join(view.members)
            or item.field("Prior answer") != prior or item.mentions() != mention_lines(view))


def open_items(root: Path) -> dict[str, QueueItem]:
    """`{Subject: item}` of every unresolved `person-cluster` item in the queue."""
    path = root / QUEUE_REL
    if not path.is_file():
        return {}
    lines = path.read_text(encoding="utf-8").replace("\r\n", "\n").split("\n")
    _, groups = parse_queue(lines)
    return {cluster_range.item.field("Subject"): cluster_range.item
            for group in groups for cluster_range in group.clusters
            if cluster_range.item.field("Type") == CLUSTER_TYPE
            and cluster_range.item.field("Subject")
            and (cluster_range.item.field("Applied") or "no").strip().lower() != "yes"}


def _open_cluster_subjects(root: Path) -> set[str]:
    return set(open_items(root))


def _junk_markers(view: "ClusterView", family_mentions: int = 1) -> bool:
    """Mechanical signs that a cluster is not worth asking about first: no quote
    at all, a description written where a name belongs, or a name heard once and
    never with a surname. It never drops a cluster — the owner is asked about
    everyone; it only sends it to the back of the order.

    The «heard once» half is judged on the family: a single mention of a name the
    base says eighty times is not thin, and sinking it would bury exactly the
    people the order exists to bring forward."""
    occurrences = view.occurrences
    if all((o.get("quote_origin") == "none") for o in occurrences):
        return True
    if len((view.display or "").split()) > 3:
        return True
    return family_mentions < 2 and not any(o.get("surname_display") for o in occurrences)


def _historical(view: "ClusterView") -> bool:
    return all(o.get("captured_by") == "backfill" for o in view.occurrences)


def name_family(view: "ClusterView") -> str:
    """The counting unit of the queue: the first name, as the owner hears it.

    A family is a unit of counting and pace, never an identity: it says how often
    a name comes up, not that the people behind it are one person. `create` and
    `attach` are decided per cluster (SDD §8.1 C.2 п. 6a). The unit is the first
    name alone, because that is what the owner reads in the question: two items
    headed «Миша» in one portion are two questions about one name, whatever the
    surnames behind them."""
    display = (view.display or "").strip()
    return pl.first_key(display.split()[0]) if display else ""


def link_mechanical(root: Path, by: str) -> dict:
    """Link the candidates whose spelling settles it: the same first key and one
    surname (`same_surname`) heard on both sides.

    Bare names are left alone on purpose. One first name covers dozens of people
    in a real base, so a mechanical merge would hand one person's mention to a
    stranger — and that is a claim the base would then carry as fact.

    Two groups become one only when every surname of the one is every surname of
    the other, no name of the one is another person's for the other
    (`people_lib.two_people`), no text or record tells them apart, and no `unlink` has: a
    chain of near spellings, or a new mention, never joins what was split."""
    snapshot = journal_snapshot(root)  # before the plan, or it guards nothing
    state = load_state(root)
    parted = pl.parted_pairs(state.folded.decisions)
    by_first: dict[str, list[dict]] = {}
    for anchor, view in open_clusters(state).items():
        first = name_family(view)
        # The surname is read the one way `occurrence_name` reads it — the last
        # token of the written name. A field filled once with a patronymic would
        # otherwise link two people who merely share a first name and a father.
        surnames = {pl.occurrence_name(o)[1] for o in view.occurrences} - {None}
        # «Speaker 1» is a label the recogniser hands out anew in every recording.
        if not first or not surnames or not all(any(c.isalpha() for c in s) for s in surnames):
            continue  # без фамилии механика не решает
        by_first.setdefault(first, []).append({
            "anchor": anchor, "stems": {pl.surname_stem(s) for s in surnames},
            "names": {pl.occurrence_name(o)[:2] for c in state.folded.cluster_of(anchor)
                      for o in state.by_cid.get(c, []) if pl.occurrence_name(o)[0]},
            "members": state.folded.cluster_of(anchor) if parted else frozenset(view.members),
            "places": {(o.get("record_id"), c.rsplit("-", 1)[0]): c for c in view.members
                       for o in state.by_cid[c] if o.get("record_id")},
            "proposed": {state.candidate_state(c).proposal for c in view.members} - {None},
            "excluded": {pid for o in view.occurrences for pid in o.get("exclude_ids") or []}})

    def one_person(a: dict, b: dict) -> bool:
        return (all(pl.same_surname(p, q) for p in a["stems"] for q in b["stems"])
                and not any(pl.two_people(*p, *q) for p in a["names"] for q in b["names"])
                # One record gave the same name two numbers: it heard two people.
                and all(b["places"].get(place, cid) == cid for place, cid in a["places"].items())
                and not (a["proposed"] & b["excluded"] or b["proposed"] & a["excluded"])
                and not (parted and any(frozenset((x, y)) in parted
                                        for x in a["members"] for y in b["members"])))

    decisions: list[dict] = []
    for members in by_first.values():
        merged: list[dict] = []
        for group in members:
            home = next((m for m in merged if one_person(m, group)), None)
            if home is None:
                merged.append(group)
                continue
            decisions += plan_link(root, "link", home["anchor"], group["anchor"], by, False,
                                   "одна фамилия при одном имени", state=state, parted=parted)
            for key in ("stems", "names", "members", "proposed", "excluded"):
                home[key] = home[key] | group[key]
            home["places"] = {**home["places"], **group["places"]}
    if decisions:
        commit(root, decisions, snapshot)
    return {"linked": len(decisions)}


def cmd_link_mechanical(args) -> dict:
    root = Path(args.root)
    require_lock(root, args.lock, getattr(args, "lock_token", None))
    return link_mechanical(root, args.by)


def _families(clusters: dict[str, ClusterView]) -> tuple[dict[str, list[str]], dict[str, int]]:
    """`{family: anchors}` and `{family: mentions}` of the open clusters."""
    families: dict[str, list[str]] = {}
    mentions: dict[str, int] = {}
    for anchor, view in clusters.items():
        family = name_family(view)
        families.setdefault(family, []).append(anchor)
        mentions[family] = mentions.get(family, 0) + len(view.occurrences)
    return families, mentions


def _held_back(view: ClusterView, mentions: int, policy: dict) -> bool:
    return policy["historical"] == "recurring" and _historical(view) and mentions < 2


def _answerable(view: ClusterView) -> tuple:
    """Order inside a family: the cluster the owner can answer comes first —
    with a surname, then repeated more often, then fresher."""
    last = max((o.get("record_date") or "") for o in view.occurrences)
    has_surname = any(o.get("surname_display") for o in view.occurrences)
    return (not has_surname, -len(view.occurrences), _descending(last), view.anchor)


def _family_order(view: ClusterView, mentions: int) -> tuple:
    """Order of the families, told by the cluster that carries the question."""
    last = max((o.get("record_date") or "") for o in view.occurrences)
    return (_junk_markers(view, mentions), -mentions, _descending(last), _answerable(view)[0], view.anchor)


def queue_plan(root: Path, state: State | None = None) -> dict:
    """Which clusters reach the queue now, in which order (SDD §8.1 C.2 п. 6a).

    The portion keeps the queue readable: the owner answers in rounds, so a
    night that renders hundreds of items renders them for nobody. A cluster left out is not lost — it is still an open candidate,
    `/minder:mem:person:add` finds it, and the next run takes it."""
    state = state or load_state(root)
    clusters = open_clusters(state)
    policy, _ = pl.load_policy(root)
    in_queue = _open_cluster_subjects(root)
    # An item the owner has answered stops counting the moment the decision
    # exists: the scan plans before it renders, and this same run archives it.
    open_subjects = {s for s in in_queue if s in clusters}
    _, mentions = _families(clusters)
    asked = {name_family(clusters[s]) for s in open_subjects}

    held_back: set[str] = set()
    # A family holds one question at a time, so the cluster that carries it is
    # the one the owner can answer: with a surname, and on a tie the one the
    # base repeats more often (SDD §8.1 C.2 п. 6a).
    best: dict[str, tuple[tuple, str]] = {}
    for anchor, view in clusters.items():
        if anchor in in_queue:
            continue
        family = name_family(view)
        if _held_back(view, mentions[family], policy):
            held_back.add(family)
            continue
        inside = _answerable(view)
        if family not in best or inside < best[family][0]:
            best[family] = (inside, anchor)
    pending: list[tuple[tuple, str, str]] = []
    for family, (_, anchor) in best.items():
        pending.append((_family_order(clusters[anchor], mentions[family]), anchor, family))
    pending.sort()

    room = max(0, int(policy["queue_open_max"]) - len(open_subjects))
    render: list[str] = []
    taken = set(asked)
    for _, anchor, family in pending:
        if family in taken or len(render) >= room:
            continue
        render.append(anchor)
        taken.add(family)
    # Ждут те имена, про которые вопроса ещё нет: у семьи, о которой уже спросили,
    # следующее упоминание — не отдельное ожидание, а продолжение того же вопроса.
    waiting = {family for _, _, family in pending if family not in taken}
    return {"render": render, "open_items": len(open_subjects),
            "waiting_families": len(waiting), "held_back_families": len(held_back),
            "policy": {"historical": policy["historical"],
                       "queue_open_max": int(policy["queue_open_max"])}}


def _descending(value: str) -> str:
    """Sort key that orders dates newest first inside an ascending sort."""
    return "".join(chr(0x10FFFF - ord(c)) if ord(c) < 0x10FFFF else c for c in value)


def cmd_queue_plan(args) -> dict:
    """The plan with everything its texts are written from (§8.1 C.2 п. 7)."""
    root = Path(args.root)
    state = load_state(root)
    plan = queue_plan(root, state)
    clusters = open_clusters(state)
    items = open_items(root)
    rewrite = sorted(a for a, item in items.items()
                     if a in clusters and item_outdated(item, clusters[a], prior_answer(state, clusters[a])))
    families, _ = _families(clusters)
    people = People(root, state)
    records, retired = person_records(root, state), retired_ids(root)
    eligible = {e["anchor"] for e in creatable(root, state, clusters)}
    entries = []
    for anchor in plan["render"] + rewrite:
        view = clusters[anchor]
        entry = _fragments(state, view)
        entry["compatible"] = people.compatible(view)
        prior = prior_answer(state, view)
        if prior != "none":
            entry["prior"] = prior
        if anchor in eligible:
            entry["eligible"] = True
        proposal = next((state.candidate_state(c) for c in reversed(view.members)
                         if state.candidate_state(c).proposal), None)
        if proposal is not None:
            entry["proposal_evidence"] = proposal.proposal_evidence
        entry["why"] = why_open(state, view, records, retired)
        namesakes = same_record(root, state, view)
        if namesakes:
            entry["same_record"] = namesakes
        if anchor in plan["render"]:
            near = [clusters[a] for a in families[name_family(view)] if a != anchor and _comparable(view, clusters[a])]
            near.sort(key=_answerable)
            if near:
                entry["near"] = [_fragments(state, v) for v in near[:NEAR_MAX]]
        entries.append(entry)
    return {**plan, "rewrite": rewrite, "clusters": entries,
            "people": people.cards({p for e in entries for p in e["compatible"] + [e.get("proposal")] if p})}


def same_record(root: Path, state: State, view: ClusterView) -> list[dict]:
    """Everybody else the records of this item know by the same first name:
    mentions in any state and registry people of `people:`, each once, with the
    surname and the registry id when there is one. A question that calls somebody
    the only one of that name is checked against this. The owner is not listed, and
    a forgotten person is not brought back."""
    written = (view.display or "").split()
    records = {o["record_id"]: (o.get("files") or [None])[0] for o in view.occurrences if o.get("record_id")}
    if not written or not records:
        return []
    resolve = successor_resolver(root)
    found: dict[str, dict] = {}

    def add(name: str, surname: str | None, pid: str | None = None) -> None:
        found.setdefault(pid or pl._norm_words(name), {
            "name": name, **({"surname": surname} if surname else {}), **({"id": pid} if pid else {})})

    def add_person(pid: str | None) -> bool:
        pid = live_person(state, resolve, pid)
        if pid is None:
            return False
        tokens = state.row(pid).cells.get("Name", "").split() or [pid]
        add(" ".join(tokens), tokens[-1] if len(tokens) > 1 else None, pid)
        return True

    for rel in dict.fromkeys(records.values()):
        text = pl._safe_text(root, rel) if rel else None
        for pid in pl._safe_items(text or "", "people"):
            row = state.row(live_person(state, resolve, pid) or "")
            if row is not None and pl.share_key(written[0], (row.cells.get("Name", "").split() or [""])[0]):
                add_person(pid)
    for cid, occs in state.by_cid.items():
        cstate = state.candidate_state(cid)
        if cid in view.members or cstate.state == "FORGOTTEN":
            continue
        for occ in occs:
            first, surname, display = pl.occurrence_name(occ)
            if occ.get("record_id") not in records or not first or not pl.share_key(written[0], first):
                continue
            if cstate.state != "ATTACHED" or not add_person(cstate.pid):
                add(display or occ["name_display"], surname)
    return list(found.values())


def why_open(state: State, view: ClusterView, people: list[pl.PersonRecord], retired: list[str]) -> list[str]:
    """Why nobody but the owner settles this: the rules of recognition and of
    automatic creation that failed, in words an item is written from. `policy` when
    none did."""
    whole = state.folded.cluster_of(view.anchor)
    occurrences = [o for cid in sorted(whole) for o in state.by_cid.get(cid, [])]
    names = {(first, surname) for first, surname, _ in map(pl.occurrence_name, occurrences) if first and surname}
    failed = {rule for group in (whole, frozenset(view.members))
              for rule in _eligibility(state, group, people, retired)["failed_rules"]}
    wholes = {pl.whole_name(o) for o in occurrences if pl.occurrence_name(o)[1]}
    answers = {name: [pl.compare_names(*name, p) for p in people] for name in wholes}
    same = any(found.count("same") > 1 for found in answers.values())
    ask = pl.two_full_names(occurrences) or any("ask" in found for found in answers.values())
    settled = any(answer in ("same", "ask") for found in answers.values() for answer in found)
    relative = any(pl.person_keys(p.name)[1] == pl.surname_stem(surname)
                   and not pl.share_key(first, p.name.split()[0])
                   for first, surname in names for p in people if len(p.name.split()) > 1)
    flagged = any((o.get("flags") or {}).get(flag) for o in occurrences for flag in pl.R7_FLAGS)
    why = [reason for reason, holds in (
        ("no_surname", not names),
        ("several_people", same),
        ("different_full_name", ask),
        ("surname_differs", "R4" in failed and not settled),
        ("role_conflict", "R6" in failed),
        ("flagged", flagged),
        ("relative", relative),
        ("forgotten_person", "R5" in failed),
        ("not_enough_known", bool(names) and not failed.isdisjoint(("R1", "R2", "R8")))) if holds]
    return why or ["policy"]


# How many mentions of the same name M3 compares with one new item.
NEAR_MAX = 3


def _comparable(view: ClusterView, other: ClusterView) -> bool:
    """Something besides the first name in common. Without it M3 has no evidence
    to find: a shared name is not one."""
    def traits(v: ClusterView) -> set[tuple]:
        out: set[tuple] = set()
        for o in v.occurrences:
            out |= {("person", p) for p in o.get("related_people") or []}
            out |= {(key, o[key]) for key in ("record_id", "role_hint", "org_hint") if o.get(key)}
        return out
    stems = [{pl.surname_stem(s) for s in (pl.occurrence_name(o)[1] for o in v.occurrences) if s}
             for v in (view, other)]
    if all(stems):
        return any(pl.levenshtein(p, q) <= pl.SURNAME_DISTANCE_MAX for p in stems[0] for q in stems[1])
    return bool(traits(view) & traits(other))


def _without_paths(mentions: list[dict]) -> list[dict]:
    """`note` already names the file."""
    return [{k: v for k, v in m.items() if k != "path" or not m.get("note")} for m in mentions]


def _fragments(state: State, view: ClusterView) -> dict:
    cluster = _round_cluster(state, view)
    return _compact({**cluster, "mentions": _without_paths(cluster["mentions"])})


def _compact(value):
    """Without the fields that say nothing."""
    if isinstance(value, dict):
        return {k: _compact(v) for k, v in value.items() if v not in (None, "", [])}
    if isinstance(value, list):
        return [_compact(v) for v in value]
    return value


CONTEXT_CHARS = 2000


class People:
    """What the model is told of registry people, each person once."""

    def __init__(self, root: Path, state: State):
        self.root, self.state = root, state
        self.firsts = {row.id: row.cells["Name"].split()[0]
                       for row in state.rows if row.cells.get("Name", "").split()}

    def compatible(self, view: ClusterView) -> list[str]:
        """Everybody whose first name may be the one written."""
        written = (view.display or "").split()
        return sorted(pid for pid, first in self.firsts.items() if written and pl.share_key(written[0], first))

    def _text(self, pid: str) -> str:
        return profile_text(self.root, pid) or ""

    def facts(self, pid: str) -> dict:
        """What M1 weighs of a person. Counters and mention lines are not here:
        they move every night and say nothing about who this is."""
        text = self._text(pid)
        lines = text.split("\n")
        bounds = pl.section_bounds(lines, "## Контекст")
        context = "\n".join(lines[bounds[0] + 1:bounds[1]]).strip() if bounds else ""
        cells = self.state.row(pid).cells
        return {"name": cells.get("Name", ""), "role": cells.get("Role", ""), "org": cells.get("Org", ""),
                "aliases": pl._safe_items(text, "aliases"), "context": context}

    def card(self, pid: str) -> dict:
        cells = self.state.row(pid).cells
        return _compact({"name": cells.get("Name", ""), "role": cells.get("Role", ""), "org": cells.get("Org", "")})

    def cards(self, pids) -> dict:
        return {pid: self.card(pid) for pid in sorted(pids) if self.state.row(pid) is not None}


# ---------------------------------------------------------------------------
# scan-plan and judge (§8.1 C.2 п. 4–5)
# ---------------------------------------------------------------------------

def creatable(root: Path, state: State, clusters: dict[str, ClusterView]) -> list[dict]:
    """The clusters the automatic-creation rule accepts."""
    people, retired = person_records(root, state), retired_ids(root)
    out = []
    for anchor, view in clusters.items():
        # R1 needs a mention captured by process; history is most of a converted base.
        if not any(o.get("captured_by") == "process" for o in view.occurrences):
            continue
        # `create` judges the open mentions it is given, `create-eligible` the whole cluster.
        if all(_eligibility(state, group, people, retired)["eligible"]
               for group in {state.folded.cluster_of(anchor), frozenset(view.members)}):
            out.append({"anchor": anchor, "candidates": view.members})
    return out


def _judged_on(view: ClusterView, facts: dict) -> str:
    """What a verdict was given on: the mentions of the cluster and what is known
    of the person. The same digest means the same question."""
    keys = ("candidate_id", "name_display", "surname_display", "quote", "role_hint", "org_hint",
            "domain", "related_people", "exclude_ids")
    mentions = sorted(json.dumps([o.get(k) for k in keys], ensure_ascii=False) for o in view.occurrences)
    return hashlib.sha1(json.dumps([mentions, facts], ensure_ascii=False, sort_keys=True)
                        .encode("utf-8")).hexdigest()


def judgments(root: Path, state: State, clusters: dict[str, ClusterView]) -> tuple[list[dict], int]:
    """The M1 questions still open, and how many are answered on the same data.

    Two kinds: a proposal of the conversion nobody has judged, and — for a
    person the rule created — each open mention of the name with no proposal of
    its own. A surname that is plainly another one is no question."""
    resolve = successor_resolver(root)
    people = People(root, state)
    facts: dict[str, dict] = {}
    made: set[str] = set()
    for d in pl.live_decisions(state.folded.decisions):
        if d.get("action") == "create" and d.get("basis") == "rule":
            pid = live_person(state, resolve, d.get("target"))
            if pid is not None:
                made.add(pid)
    asked: list[tuple[tuple, dict]] = []
    answered = 0
    for anchor, view in clusters.items():
        proposals = {(cs.proposal, cs.proposal_basis) for cs in map(state.candidate_state, view.members) if cs.proposal}
        wanted = {live_person(state, resolve, pid) for pid, basis in proposals if basis == "legacy"} - {None}
        if not proposals:
            stems = {pl.surname_stem(s) for s in (pl.occurrence_name(o)[1] for o in view.occurrences) if s}
            for pid in made.intersection(people.compatible(view)) if made else ():
                own = pl.person_keys(state.row(pid).cells.get("Name", ""))[1]
                if own is None or all(pl.levenshtein(own, stem) <= pl.SURNAME_DISTANCE_MAX for stem in stems):
                    wanted.add(pid)
        for pid in sorted(wanted):
            members = [c for c in view.members if may_be(state, resolve, c, pid)]
            if not members:
                continue
            seen = _judged_on(view, facts.setdefault(pid, people.facts(pid)))
            if any(state.candidate_state(c).judged.get(pid, {}).get("seen") == seen for c in view.members):
                answered += 1
                continue
            last = max(o.get("record_date") or "" for o in view.occurrences)
            asked.append(((not proposals, _descending(last), anchor, pid),
                          {"anchor": anchor, "person": pid, "candidates": members}))
    return [entry for _, entry in sorted(asked, key=lambda a: a[0])], answered


def scan_plan(root: Path) -> dict:
    """What lint Scan C.2 needs a model for, from one read of the state (§8.1):
    the clusters to create a person from, and the first `JUDGE_MAX` questions
    «is this that person?», each with its fragments. Everything else is a count."""
    state = load_state(root)
    clusters = open_clusters(state)
    people = People(root, state)

    def fragments(anchor: str) -> dict:
        view = _round_cluster(state, clusters[anchor])
        return _compact({"name": view["name"], "mentions": _without_paths(view["mentions"])})

    create = [{**entry, **fragments(entry["anchor"])} for entry in creatable(root, state, clusters)]
    questions, answered = judgments(root, state, clusters)
    portion = questions[:pl.JUDGE_MAX]
    index = {p["id"]: p for p in build_index(root)["people"]} if portion else {}
    cards: dict[str, dict] = {}
    judge = []
    for entry in portion:
        pid, view = entry["person"], clusters[entry["anchor"]]
        others = [p for p in people.compatible(view) if p != pid]
        cards.update({p: c for p, c in people.cards(others).items() if p not in cards})
        if "context" not in cards.get(pid, {}):
            facts = people.facts(pid)
            cut = len(facts["context"]) > CONTEXT_CHARS
            cards[pid] = {**_compact(facts), "context": facts["context"][:CONTEXT_CHARS],
                          "domain_counts": index[pid]["domain_counts"],
                          **({"context_cut": profile_rel(pid)} if cut else {})}
        related = {p for o in view.occurrences for p in o.get("related_people") or []}
        met = {p: n for p, n in sorted(index[pid]["circle"].items()) if p in related}
        judge.append({**entry, **fragments(entry["anchor"]), "compatible": others, "circle": met})
    return {"open_clusters": len(clusters), "create": create, "judge": judge,
            "judge_left": len(questions) - len(portion), "judged": answered, "people": cards}


def cmd_scan_plan(args) -> dict:
    return scan_plan(Path(args.root))


def judge_verdicts(root: Path, verdicts, by: str) -> dict:
    """Write M1 verdicts, one after another. `same` attaches under
    `attach_context: auto` and proposes under `journal` or when the names are a
    question for the owner (`people_lib.is_question`); `different` drops the
    proposal of that person; `unknown` leaves everything as it is. What did not
    end in an attach is written down with what it was given on, so the question
    is not asked again until the mentions or the person change."""
    if not (isinstance(verdicts, list) and all(
            isinstance(v, dict) and all(isinstance(v.get(k), str) and v[k].strip()
                                        for k in ("anchor", "person", "evidence"))
            and v.get("verdict") in pl.VERDICTS for v in verdicts)):
        raise CoreError("E_SCHEMA", f"judge takes [{{anchor, person, verdict: one of {pl.VERDICTS}, evidence}}]")
    auto = pl.load_policy(root)[0]["attach_context"] == "auto"
    resolve = successor_resolver(root)
    results, counted = [], False
    for v in verdicts:
        result = {"anchor": v["anchor"], "person": v["person"]}
        results.append(result)
        try:
            snapshot = journal_snapshot(root)
            state = load_state(root)
            view = next((c for c in open_clusters(state).values() if v["anchor"] in c.members), None)
            if view is None:
                raise CoreError("E_NOT_OPEN", f"{v['anchor']} is not an open candidate")
            pid = live_person(state, resolve, v["person"])
            if pid is None:
                raise CoreError("E_PERSON_NOT_LIVE", f"{v['person']} is not a live person in the registry")
            members = [c for c in view.members if may_be(state, resolve, c, pid)]
            if not members:
                refuse_undone(view.anchor, any(pl.taken_back(state.candidate_state(c), pid, resolve)
                                               for c in view.members))
                raise CoreError("E_EXCLUDED", f"the text of {view.anchor} excludes {pid}")
            mentions = [o for c in members for o in state.by_cid[c]]
            if v["verdict"] == "same" and auto and not pl.is_question(person_records(root, state), mentions, pid):
                try:
                    decisions = plan_attach(root, members, pid, "context", by, v["evidence"])
                    commit(root, decisions, snapshot, count=False)
                    counted = True
                    result["outcome"] = "attached"
                    continue
                except CoreError as exc:
                    if exc.exit_code == EXIT_STATE:
                        raise
                    # The note would not take the answer; the verdict still stands.
                    result["error"] = exc.code
            seen = _judged_on(view, People(root, state).facts(pid))
            ts = utc_now()
            commit(root, [make_decision("judge", c, pid, "context", by, ts, [], reason=v["verdict"],
                                        evidence=v["evidence"], seen=seen) for c in members], snapshot)
            result["outcome"] = {"same": "proposed", "different": "rejected", "unknown": "kept"}[v["verdict"]]
        except CoreError as exc:
            if exc.exit_code == EXIT_STATE:
                raise
            result.update(outcome="refused", error=exc.code)
    if counted:
        recount(root)
    return {"results": results}


def cmd_judge(args) -> dict:
    root = Path(args.root)
    require_lock(root, args.lock, getattr(args, "lock_token", None))
    return judge_verdicts(root, _load_json_file(args.json_file), args.by)


def _round_cluster(state: State, view: ClusterView) -> dict:
    proposals = [p for p in (state.candidate_state(c).proposal for c in view.members) if p]
    return {"anchor": view.anchor, "candidates": view.members, "name": view.display,
            "proposal": proposals[-1] if proposals else None,
            "mentions": [{"candidate": o["candidate_id"], "note": o.get("record_id"),
                          "path": (o.get("files") or [None])[0], "date": o.get("record_date"),
                          "name": o.get("name_display"), "quote": o.get("quote") or "",
                          "role": o.get("role_hint"), "org": o.get("org_hint"),
                          "domain": o.get("domain"), "people": o.get("related_people") or [],
                          "excludes": o.get("exclude_ids") or []} for o in view.occurrences]}


def round_plan(root: Path, size: int, out_dir: Path) -> dict:
    """The next names to ask about, each with every open mention of it (SDD §11.1).

    An item of the queue carries one cluster, and in history one cluster is one
    mention: answered item by item, a name said a hundred times is a hundred
    questions. A round reads the state instead of the queue file, so it needs no
    lint run between rounds and never asks what the last answer settled.

    The mentions go to one file per name outside the base: together they are far
    more than one reader can hold, and each name is judged on its own. `item` is the
    queue item of the name; when several are open, `items` lists them all."""
    if size < 1:
        raise CoreError("E_SCHEMA", "--size must be a positive number")
    base, out_dir = root.resolve(), out_dir.resolve()
    if out_dir == base or base in out_dir.parents:
        raise CoreError("E_OUT_IN_BASE", "--out must be a directory outside the base")
    state = load_state(root)
    clusters = open_clusters(state)
    policy, _ = pl.load_policy(root)
    families, mentions = _families(clusters)
    items: dict[str, list[str]] = {}
    for subject in sorted(_open_cluster_subjects(root)):
        if subject in clusters:
            items.setdefault(name_family(clusters[subject]), []).append(subject)
    ordered: list[tuple[tuple, str]] = []
    held_back = 0
    for family, anchors in families.items():
        if family not in items and all(_held_back(clusters[a], mentions[family], policy) for a in anchors):
            held_back += 1
            continue
        anchors.sort(key=lambda a: _answerable(clusters[a]))
        ordered.append((_family_order(clusters[anchors[0]], mentions[family]), family))
    ordered.sort()
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in out_dir.glob("name-*.json"):
        stale.unlink()
    names = []
    for number, (_, family) in enumerate(ordered[:size], 1):
        views = [clusters[a] for a in families[family]]
        subjects = items.get(family) or [None]
        entry = {"name": views[0].display.split()[0], "mentions": mentions[family],
                 "clusters": len(views), "item": subjects[0],
                 **({"items": subjects} if len(subjects) > 1 else {}),
                 "prior": next((p for p in (prior_answer(state, v) for v in views) if p != "none"), "none"),
                 "file": f"name-{number:03d}.json"}
        pl._write_text(out_dir / entry["file"], json.dumps(
            dict(entry, clusters=[_round_cluster(state, v) for v in views]),
            ensure_ascii=False, indent=1) + "\n")
        names.append(entry)
    left = [family for _, family in ordered[size:]]
    return {"names": names, "names_left": len(left),
            "mentions_left": sum(mentions[f] for f in left), "held_back_names": held_back}


def cmd_round_plan(args) -> dict:
    return round_plan(Path(args.root), args.size, Path(args.out))


def _already_archived(archive_text: str, subject: str, action: str) -> bool:
    """Whether the archive already carries THIS answer about the subject.

    The subject alone does not settle it: a cluster merged in one round can be
    anchored again and asked about a second time, and the block from the first
    round is no record of the second answer."""
    for block in archive_text.replace("\r\n", "\n").split("\n---\n"):
        lines = block.split("\n")
        if f"**Subject:** {subject}" in lines and f"**Resolution-action:** {action}" in lines:
            return True
    return False


def plan_render_queue(root: Path, texts_doc) -> tuple[dict[str, str], list[str], list[str]]:
    if not (isinstance(texts_doc, dict) and isinstance(texts_doc.get("date"), str)
            and re.fullmatch(r"\d{4}-\d{2}-\d{2}", texts_doc["date"])
            and isinstance(texts_doc.get("run_id"), str) and texts_doc["run_id"].strip()
            and isinstance(texts_doc.get("items", {}), dict)):
        raise CoreError("E_SCHEMA", "texts file: {date: YYYY-MM-DD, run_id, items: {anchor: texts}}")
    date, run_id, texts = texts_doc["date"], texts_doc["run_id"], texts_doc.get("items", {})
    state = load_state(root)
    clusters = open_clusters(state)

    queue_path = root / QUEUE_REL
    queue_text = queue_path.read_text(encoding="utf-8") if queue_path.is_file() else "# Clarifications\n"
    lines = queue_text.replace("\r\n", "\n").split("\n")
    open_at, groups = parse_queue(lines)
    archive_path = root / ARCHIVE_REL
    archive_text = archive_path.read_text(encoding="utf-8") if archive_path.is_file() else "# Clarifications Archive\n"

    existing: dict[str, tuple[int, ClusterRange]] = {}
    for index, group in enumerate(groups):
        for cluster_range in group.clusters:
            subject = cluster_range.item.field("Subject")
            if cluster_range.item.field("Type") == CLUSTER_TYPE and subject:
                existing[subject] = (index, cluster_range)

    planned = set(queue_plan(root, state)["render"])
    missing: list[str] = []
    rewrites: dict[str, list[str]] = {}
    new_items: list[str] = []
    for anchor, view in clusters.items():
        prior = prior_answer(state, view)
        entry = texts.get(anchor)
        if anchor in existing:
            item = existing[anchor][1].item
            changed = item_outdated(item, view, prior)
            if entry is not None:
                entry = _validate_texts(anchor, entry)
                changed = changed or (item.field("Proposal") != entry["proposal"]
                                      or item.field("Suggested action") != entry["suggested_action"])
            if not changed:
                continue
            if entry is None:
                missing.append(anchor)
                continue
            _check_dismissal(anchor, entry, view)
            _check_namesakes(root, state, anchor, entry, view)
            rewrites[anchor] = _with_carried_fields(item_lines(date, view, entry, prior), item)
        else:
            if anchor not in planned:
                continue  # its turn comes when the queue has room (§8.1 C.2 п. 6a)
            if entry is None and anchor in texts:
                missing.append(anchor)
                continue
            if entry is None:
                missing.append(anchor)
                continue
            new_items.append(anchor)
            entry = _validate_texts(anchor, entry)
            _check_dismissal(anchor, entry, view)
            _check_namesakes(root, state, anchor, entry, view)
            rewrites[anchor] = item_lines(date, view, entry, prior)
    if missing:
        raise CoreError("E_TEXTS_MISSING", "clusters whose item must be written have no texts",
                        anchors=sorted(missing))
    unplanned = sorted(a for a in texts
                       if a in clusters and a not in planned and a not in existing)
    if unplanned:
        raise CoreError("E_NOT_PLANNED",
                        "these clusters are not in this run's portion; queue-plan decides the order",
                        anchors=unplanned)

    member_anchor = {c: a for a, v in clusters.items() for c in v.members}
    changes: dict[int, list[tuple[ClusterRange, list[str] | None]]] = {}
    blocks: list[list[str]] = []
    rendered: list[str] = []
    archived: list[str] = []
    for subject, (index, cluster_range) in existing.items():
        if subject in clusters:
            if subject in rewrites:
                changes.setdefault(index, []).append((cluster_range, rewrites[subject]))
                rendered.append(subject)
            continue
        if subject in member_anchor:
            links = pl.live_links(state.folded.decisions, members={subject})
            action = f"merged-into {member_anchor[subject]}"
            rationale = _rationale(links[-1] if links else None)
        else:
            terminal = resolution_of(state, subject)
            if terminal is None:
                continue  # §5.9: the subject is not resolved and has no new anchor
            action, rationale = f"resolved-by {terminal['decision_id']}", _rationale(terminal)
        changes.setdefault(index, []).append((cluster_range, None))
        if _already_archived(archive_text, subject, action):
            continue  # resolve wrote this very answer down; a second block would say it twice
        blocks.append(archive_block(cluster_range.item, subject, action, rationale))
        archived.append(subject)

    run_prefix = f"## lint {date} {run_id}"
    run_index = next((i for i, g in enumerate(groups) if lines[g.header_index] == run_prefix
                      or lines[g.header_index].startswith(run_prefix + " (")), None)
    appended = [rewrites[anchor] for anchor in new_items]
    rendered += new_items

    out = list(lines)
    touched = set(changes) | ({run_index} if run_index is not None and appended else set())
    for index in sorted(touched, reverse=True):
        group = groups[index]
        segment = out[group.header_index:group.end]
        base = group.header_index
        for cluster_range, replacement in sorted(changes.get(index, []), key=lambda c: c[0].start, reverse=True):
            s, e = cluster_range.start - base, cluster_range.end - base
            if replacement is None:
                if cluster_range.closed and e < len(segment) and segment[e] == "":
                    e += 1  # the blank line after the item's `---` leaves with it
                del segment[s:e]
            else:
                segment[s:e] = replacement + (["", "---"] if cluster_range.closed else [])
        if index == run_index:
            at = len(segment)
            while at > 1 and segment[at - 1].strip() == "":
                at -= 1
            for item in appended:
                block = _item_block(item)
                segment[at:at] = block
                at += len(block)
        segment[0] = _counted_header(segment)
        if all(line.strip() in ("", "---") for line in segment[1:]):
            segment = []  # §5.9: nothing but the heading and separators is left
        out[group.header_index:group.end] = segment

    if run_index is None and appended:
        segment = [f"{run_prefix} (0 items — )"]
        for item in appended:
            segment += _item_block(item)
        segment.append("")
        segment[0] = _counted_header(segment)
        if groups:
            at = groups[0].header_index
        elif open_at is not None:
            at = open_at + 1
            if at < len(out) and out[at] == "":
                at += 1
        else:
            out = _core(out) + ["", OPEN_ITEMS, ""]
            at = len(out)
        out[at:at] = segment

    new_queue = queue_text
    if out != lines:
        new_queue = "\n".join(out)
        if not new_queue.endswith("\n"):
            new_queue += "\n"
    new_archive = archive_text
    if blocks:
        archive_lines = archive_text.replace("\r\n", "\n").split("\n")
        try:
            at = next(i for i, line in enumerate(archive_lines) if line.strip() == RESOLVED_ITEMS)
        except StopIteration:
            archive_lines = _core(archive_lines) + ["", RESOLVED_ITEMS, ""]
            at = len(archive_lines) - 2
        insert_at = at + 2 if at + 1 < len(archive_lines) and archive_lines[at + 1] == "" else at + 1
        for block in reversed(blocks):
            archive_lines[insert_at:insert_at] = block
        new_archive = "\n".join(archive_lines)
        if not new_archive.endswith("\n"):
            new_archive += "\n"
    return {"queue": new_queue, "archive": new_archive}, sorted(rendered), sorted(archived)


def cmd_render_queue(args) -> dict:
    root = Path(args.root)
    require_lock(root, args.lock, getattr(args, "lock_token", None))
    docs, rendered, archived = plan_render_queue(root, _load_json_file(args.texts_file))
    for rel, key in ((QUEUE_REL, "queue"), (ARCHIVE_REL, "archive")):
        path = root / rel
        current = path.read_text(encoding="utf-8") if path.is_file() else None
        # Written whenever the text changed: a subject resolve already archived
        # leaves the queue with nothing rendered or archived, yet one item fewer.
        if current is not None and docs[key] != current or current is None and (rendered or archived):
            pl._write_text(path, docs[key])
    return {"rendered": rendered, "archived": archived}


# ---------------------------------------------------------------------------
# Read operations: index (§7.1), recognize (§7.2), candidate-id, state, create-eligible
# ---------------------------------------------------------------------------

def person_records(root: Path, state: State) -> list[pl.PersonRecord]:
    """Live rows with their learned aliases, plus the owner (recognition skips it)."""
    records = []
    for row in state.rows:
        text = profile_text(root, row.id) or ""
        records.append(pl.PersonRecord(row.id, row.cells.get("Name", ""),
                                       aliases=tuple(pl._safe_items(text, "aliases"))))
    records += [p for p in registry_people(root, state) if p.owner]
    return records


def build_index(root: Path) -> dict:
    state = load_state(root)
    live = {row.id for row in state.rows}
    domain: dict[str, dict[str, int]] = {pid: {"work": 0, "personal": 0} for pid in live}
    circle: dict[str, dict[str, int]] = {pid: {} for pid in live}
    projects: dict[str, dict[str, int]] = {pid: {} for pid in live}
    for rel in pl._corpus_files(root):
        if rel.startswith(pl.PROFILE_DIR + "/"):
            continue
        text = pl._safe_text(root, rel)
        if text is None:
            continue
        people = list(dict.fromkeys(pl._safe_items(text, "people")))
        present = [pid for pid in people if pid in live]
        if not present:
            continue
        origin = pl.fm_scalar(text, "origin")
        is_record = pl.fm_scalar(text, "layer") == "record"
        file_projects = list(dict.fromkeys(pl._safe_items(text, "projects")))
        for pid in present:
            if is_record and origin in ("work", "personal"):
                domain[pid][origin] += 1
            for other in people:
                if other != pid:
                    circle[pid][other] = circle[pid].get(other, 0) + 1
            for project in file_projects:
                projects[pid][project] = projects[pid].get(project, 0) + 1
    entries = []
    for record in person_records(root, state):
        if record.owner:
            continue
        fk, stem = pl.person_keys(record.name)
        row = state.row(record.id)
        aliases = []
        for alias in record.aliases:
            afk, astem = pl.person_keys(alias)
            aliases.append({"name": alias, "key": f"{afk}|{astem or ''}"})
        entries.append({
            "id": record.id, "name": record.name, "first_key": fk, "surname_stem": stem,
            "aliases": aliases, "role": row.cells.get("Role") or None, "org": row.cells.get("Org") or None,
            "domain_counts": domain[record.id], "circle": circle[record.id],
            "projects": projects[record.id], "profile_path": profile_rel(record.id),
        })
    return {"people": sorted(entries, key=lambda e: e["id"]),
            "dismissed_keys": sorted(live_dismissal_keys(state))}


def cmd_index(args) -> dict:
    root = Path(args.root)
    index = build_index(root)
    pl._write_text(Path(args.out), json.dumps(index, ensure_ascii=False, indent=2) + "\n")
    return {"out": args.out, "people": len(index["people"])}


def cmd_recognize(args) -> dict:
    root = Path(args.root)
    state = load_state(root)
    return pl.recognize(person_records(root, state), args.name_display, surname=args.surname,
                        dismissed_keys=live_dismissal_keys(state))


def cmd_candidate_id(args) -> dict:
    try:
        return {"candidate_id": pl.candidate_id(args.record_id, args.created, args.name_display, args.ordinal)}
    except ValueError as exc:
        raise CoreError("E_SCHEMA", str(exc)) from exc


def state_report(root: Path, only: str | None = None) -> dict:
    state = load_state(root)
    folded = state.folded
    key = lambda c: (folded.first_captured.get(c, "9999"), c)  # noqa: E731
    live = pl.live_decisions(folded.decisions)
    terminal_by_cid = {}
    for d in live:
        if d.get("candidate_id") and d.get("action") in pl.TERMINAL_ACTIONS:
            terminal_by_cid[d["candidate_id"]] = d
    candidates = {}
    for cid in sorted(state.by_cid, key=key):
        if only is not None and cid != only:
            continue
        st = state.candidate_state(cid)
        candidates[cid] = {"state": st.state, "pid": st.pid, "reason": st.reason,
                           "anchor": folded.anchor(cid), "cluster": sorted(folded.cluster_of(cid), key=key),
                           "proposal": st.proposal}
    clusters = sorted((sorted(c, key=key) for c in folded.clusters()), key=lambda c: key(c[0]))
    proposals = owner_decided = matched = 0
    for cid in state.by_cid:
        st = state.candidate_state(cid)
        if st.proposal:
            proposals += 1
        d = terminal_by_cid.get(cid)
        if d is not None and d.get("basis") == "owner":
            owner_decided += 1
            if d.get("action") in ("attach", "create") and st.proposal and d.get("target") == st.proposal:
                matched += 1
    return {"candidates": candidates, "clusters": clusters,
            "stats": {"proposals": proposals, "owner_decided": owner_decided, "matched": matched}}


def cmd_profile_occurrences(args) -> dict:
    root = Path(args.root)
    path = root / args.profile
    if not pl._DATE_RE.match(args.date):
        raise CoreError("E_SCHEMA", f"--date must be YYYY-MM-DD, got {args.date!r}")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise CoreError("E_SCHEMA", f"{args.profile} cannot be read: {exc}") from exc
    existing = pl.read_jsonl(root / pl.BUFFER_REL)
    return {"occurrences": pl.profile_occurrences(text, args.date, existing)}


def cmd_state(args) -> dict:
    return state_report(Path(args.root), args.candidate)


def cmd_create_eligible(args) -> dict:
    root = Path(args.root)
    state = load_state(root)
    if args.anchor not in state.by_cid:
        raise CoreError("E_UNKNOWN_CANDIDATE", f"{args.anchor} is not in the occurrence buffer")
    return _eligibility(state, state.folded.cluster_of(args.anchor), person_records(root, state), retired_ids(root))


def _eligibility(state: State, members, people: list[pl.PersonRecord], retired: list[str]) -> dict:
    occurrences = [o for cid in sorted(members) for o in state.by_cid.get(cid, [])]
    return pl.create_eligible(occurrences, pl.live_links(state.folded.decisions, members=members), people, retired)


# ---------------------------------------------------------------------------
# link / unlink / propose (§9.2)
# ---------------------------------------------------------------------------

def _live_link(state: State, a: str, b: str) -> dict | None:
    pair = {a, b}
    found = [link for link in pl.live_links(state.folded.decisions, members=pair)
             if {link["candidate_id"], link["target"]} == pair]
    return found[-1] if found else None


def plan_link(root: Path, action: str, cid: str, target: str, by: str, role_conflict: bool,
              evidence: str | None, ts: str | None = None, state: State | None = None,
              parted: dict | None = None) -> list[dict]:
    state = state or load_state(root)
    for c in (cid, target):
        if c not in state.by_cid:
            raise CoreError("E_UNKNOWN_CANDIDATE", f"{c} is not in the occurrence buffer")
    existing = _live_link(state, cid, target)
    basis = "owner" if by in ("resolve", "person-add") else "context"
    ts = ts or utc_now()
    if action == "link":
        for c in (cid, target):
            if state.candidate_state(c).state != "OPEN":
                raise CoreError("E_NOT_OPEN", f"{c} is {state.candidate_state(c).state}")
        if existing is not None:
            return []
        if basis != "owner":
            parted = pl.parted_pairs(state.folded.decisions) if parted is None else parted
            if parted and any(parted.get(frozenset((x, y)), {}).get("basis") == "owner"
                              for x in state.folded.cluster_of(cid) for y in state.folded.cluster_of(target)):
                raise CoreError("E_UNDONE", f"the owner has told {cid} and {target} apart; only they join them again")
        return [make_decision("link", cid, target, basis, by, ts, [], role_conflict=role_conflict,
                              evidence=evidence)]
    if existing is None:
        raise CoreError("E_NO_LINK", f"{cid} and {target} are not linked")
    return [make_decision("unlink", cid, target, basis, by, ts, [], evidence=evidence,
                          reverses=existing["decision_id"])]


def cmd_link(args) -> dict:
    root = Path(args.root)
    require_lock(root, args.lock, getattr(args, "lock_token", None))
    snapshot = journal_snapshot(root)
    decisions = plan_link(root, args.command, args.candidate, args.target, args.by,
                          args.role_conflict == "true", args.evidence)
    if not decisions:
        return {"noop": True}
    commit(root, decisions, snapshot)
    return {"decisions": [d["decision_id"] for d in decisions]}


def plan_propose(root: Path, cid: str, pid: str, basis: str, by: str, evidence: str,
                 ts: str | None = None) -> list[dict]:
    state = load_state(root)
    if cid not in state.by_cid:
        raise CoreError("E_UNKNOWN_CANDIDATE", f"{cid} is not in the occurrence buffer")
    if state.candidate_state(cid).state != "OPEN":
        raise CoreError("E_NOT_OPEN", f"{cid} is {state.candidate_state(cid).state}")
    if state.candidate_state(cid).proposal == pid:
        return []
    if state.row(pid) is None:
        raise CoreError("E_PERSON_NOT_LIVE", f"{pid} is not a live person in the registry")
    if any(pid in (o.get("exclude_ids") or []) for o in state.by_cid[cid]):
        raise CoreError("E_EXCLUDED", f"the text of {cid} excludes {pid}")
    refuse_undone(cid, pl.taken_back(state.candidate_state(cid), pid, successor_resolver(root)))
    return [make_decision("propose", cid, pid, basis, by, ts or utc_now(), [], evidence=evidence)]


def cmd_propose(args) -> dict:
    root = Path(args.root)
    require_lock(root, args.lock, getattr(args, "lock_token", None))
    snapshot = journal_snapshot(root)
    decisions = plan_propose(root, args.candidate, args.person, args.basis, args.by, args.evidence)
    if not decisions:
        return {"noop": True}
    commit(root, decisions, snapshot)
    return {"decisions": [d["decision_id"] for d in decisions]}


# ---------------------------------------------------------------------------
# check (§9.9) as a command
# ---------------------------------------------------------------------------

class CheckExit(Exception):
    def __init__(self, result: dict, exit_code: int):
        self.result = result
        self.exit_code = exit_code


def cmd_check(args) -> dict:
    root = Path(args.root)
    before = None
    if args.registry_before:
        try:
            before = [line.strip() for line in Path(args.registry_before).read_text(encoding="utf-8").splitlines()
                      if line.strip()]
        except (OSError, UnicodeDecodeError) as exc:
            raise CoreError("E_SCHEMA", f"{args.registry_before}: {exc.__class__.__name__}") from exc
    classes = pl.check(root, scope=args.scope, files=args.files, registry_before=before)
    gate = pl.gate_failed(classes)
    result = {"classes": classes, "gate_failed": gate}
    if args.fail and ((args.scope == "all" and classes) or (args.scope == "files" and gate)):
        raise CheckExit(result, 1)
    return result


# ---------------------------------------------------------------------------
# append-occurrence (§9.2)
# ---------------------------------------------------------------------------

def _load_json_file(path: str):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CoreError("E_SCHEMA", f"{path}: not a readable JSON file ({exc.__class__.__name__})") from exc


def append_occurrence(root: Path, obj) -> dict:
    if not isinstance(obj, dict):
        raise CoreError("E_SCHEMA", "the occurrence is not a JSON object")
    obj = dict(obj)
    obj.setdefault("schema", 2)
    obj.setdefault("captured_at", utc_now())
    obj.setdefault("captured_by", "process")
    obj.setdefault("legacy_sha1", None)
    ordered = {key: obj[key] for key in pl.OCCURRENCE_FIELDS if key in obj}
    ordered.update({k: v for k, v in obj.items() if k not in ordered})
    errors = pl.validate_occurrence(ordered)
    if not errors and ordered["quote_origin"] != "none":
        if not pl.name_pattern(ordered["name_display"]).search(ordered["quote"]):
            errors.append("quote does not contain the displayed name")
    if errors:
        raise CoreError("E_SCHEMA", "; ".join(errors))

    cid = ordered["candidate_id"]

    def comparable(occ: dict) -> str:
        return json.dumps({k: v for k, v in occ.items() if k != "captured_at"}, ensure_ascii=False, sort_keys=True)

    canonical = comparable(ordered)
    for existing in pl.read_jsonl(root / pl.BUFFER_REL):
        if existing.get("candidate_id") != cid:
            continue
        if comparable(existing) == canonical:
            return {"candidate_id": cid, "noop": True}
        if existing.get("record_id") != ordered["record_id"]:
            raise CoreError("E_CANDIDATE_ID_COLLISION",
                            f"{cid} already belongs to record {existing.get('record_id')}")

    if ordered["captured_by"] == "process":
        if names_owner(registry_people(root, load_state(root)), *pl.whole_name(ordered)):
            raise CoreError("E_OWNER", f"«{ordered['name_display']}» is the owner of this base, not a candidate: "
                                       "their id goes into `people:`, without a marker")
        token = pl.marker(cid)
        for rel in ordered["files"]:
            path = root / rel
            text = path.read_text(encoding="utf-8") if path.is_file() else None
            if text is None or (token not in text and cid not in pl._safe_items(text, "people_pending")):
                raise CoreError("E_SURFACE_MISSING", f"{rel} carries neither a marker nor a pending link for {cid}")

    pl.append_jsonl(root / pl.BUFFER_REL, ordered)
    return {"candidate_id": cid}


def cmd_append_occurrence(args) -> dict:
    root = Path(args.root)
    require_lock(root, args.lock, getattr(args, "lock_token", None))
    return append_occurrence(root, _load_json_file(args.json_file))


# ---------------------------------------------------------------------------
# apply-pending (§9.1)
# ---------------------------------------------------------------------------

def apply_pending(root: Path) -> dict:
    state = load_state(root)
    resolver = successor_resolver(root)
    applied: list[dict] = []
    drift: list[str] = []
    for d, status in pl.decision_statuses(root, state.folded.decisions, resolver):
        if status == "applied":
            continue
        if status == "drift":
            drift.append(d["decision_id"])
            continue
        for edit in pl.translate_edits(d["edits"], resolver):
            if not pl.edit_applied(root, edit):
                pl.apply_edit(root, edit)
        applied.append(d)
    if needs_recount(applied):
        recount(root)
    return {"applied": [d["decision_id"] for d in applied], "drift": drift}


def cmd_apply_pending(args) -> dict:
    root = Path(args.root)
    require_lock(root, args.lock, getattr(args, "lock_token", None))
    return apply_pending(root)


# ---------------------------------------------------------------------------
# recount (§13)
# ---------------------------------------------------------------------------

def _set_cells(line: str, positions: dict[int, str]) -> str:
    """Replace the cells at `positions` (0-based, header order) and leave every
    other cell of the row exactly as written."""
    parts = pl.TABLE_PIPE_RE.split(line)
    for index, value in positions.items():
        slot = index + 1
        if slot < len(parts) - 1:
            parts[slot] = f" {value} " if value != "" else "  "
    return "|".join(parts)


def recount(root: Path) -> list[str]:
    """Write `Mentions` and `Last` for every live person row and order
    `## People` by mentions, then id; a `Profile` cell that says there is no
    profile, or that it is archived, names the one that exists. Returns the ids
    whose values changed."""
    path = root / pl.REGISTRY_REL
    if not path.exists():
        return []
    counts = pl.count_mentions(root)
    original = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    lines = original.split("\n")
    changed: list[str] = []
    for section in pl.LIVE_PERSON_SECTIONS:
        table = pl.writable_registry_table(lines, section)
        if table is None or "Mentions" not in table.headers or "Last" not in table.headers:
            continue
        mentions_at = table.headers.index("Mentions")
        last_at = table.headers.index("Last")
        profile_at = table.headers.index("Profile") if "Profile" in table.headers else None
        keyed: list[tuple[int, str, str]] = []
        for i in table.row_indexes:
            cells = pl.table_cells(lines[i])
            entity = cells[0].strip("*_` ").strip() if cells else ""
            if not entity or not pl.REGISTRY_ID_SHAPE.match(entity):
                keyed.append((0, entity, lines[i]))
                continue
            n, last = counts.get(entity, (0, None))
            old_n = cells[mentions_at] if mentions_at < len(cells) else ""
            old_last = cells[last_at] if last_at < len(cells) else ""
            if old_n != str(n) or old_last != (last or ""):
                changed.append(entity)
                lines[i] = _set_cells(lines[i], {mentions_at: str(n), last_at: last or ""})
            cell = cells[profile_at] if profile_at is not None and profile_at < len(cells) else None
            if (cell is not None and (cell in _EMPTY_CELLS or cell == f"[[{entity}]] (archived)")
                    and (root / profile_rel(entity)).is_file()):
                lines[i] = _set_cells(lines[i], {profile_at: f"[[{entity}]]"})
                changed.append(entity)
            keyed.append((n, entity, lines[i]))
        if section == "## People" and table.row_indexes:
            ordered = [line for _, _, line in sorted(keyed, key=lambda k: (-k[0], k[1]))]
            for i, line in zip(table.row_indexes, ordered):
                lines[i] = line
    new_text = "\n".join(lines)
    if new_text != original:
        pl._write_text(path, new_text)
    return sorted(set(changed))


def cmd_recount(args) -> dict:
    root = Path(args.root)
    require_lock(root, args.lock, getattr(args, "lock_token", None))
    return {"changed": recount(root)}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", default=str(DEFAULT_ROOT),
                        help="the zettelkasten/ root (default: this engine's)")
    locked = argparse.ArgumentParser(add_help=False, parents=[common])
    locked.add_argument("--lock", required=True, choices=sorted(LOCK_FILES))
    locked.add_argument("--lock-token", help="the token `locks.py acquire` printed")

    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("append-occurrence", parents=[locked], help="append one occurrence")
    p.add_argument("--json-file", required=True)
    p.set_defaults(handler=cmd_append_occurrence)

    p = sub.add_parser("attach", parents=[locked], help="link open candidates to a person")
    p.add_argument("--candidate", action="append", required=True)
    p.add_argument("--person", required=True)
    p.add_argument("--basis", required=True, choices=("alias", "context", "owner"))
    p.add_argument("--by", required=True, choices=("process", "lint", "resolve", "person-add"))
    p.add_argument("--evidence")
    p.set_defaults(handler=cmd_attach)

    p = sub.add_parser("create", parents=[locked], help="make a person from open candidates")
    p.add_argument("--candidate", action="append", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--role")
    p.add_argument("--org")
    p.add_argument("--origin", required=True, choices=("work", "personal", "external"))
    p.add_argument("--is-sensitive", required=True, choices=("true", "false"))
    p.add_argument("--context-file", required=True)
    p.add_argument("--basis", required=True, choices=("rule", "owner"))
    p.add_argument("--by", required=True, choices=("lint", "resolve", "person-add"))
    p.add_argument("--accept-conflicts", action="store_true")
    p.add_argument("--evidence")
    p.set_defaults(handler=cmd_create)

    p = sub.add_parser("dismiss", parents=[locked], help="dismiss open candidates")
    p.add_argument("--candidate", action="append", required=True)
    p.add_argument("--reason", required=True, choices=pl.DISMISS_REASONS)
    p.add_argument("--by", required=True, choices=("resolve", "person-add"))
    p.set_defaults(handler=cmd_dismiss)

    p = sub.add_parser("detach", parents=[locked], help="reverse a candidate's last attach, create or dismiss")
    p.add_argument("--candidate", required=True)
    p.add_argument("--by", required=True, choices=("resolve", "person-add"))
    p.set_defaults(handler=cmd_detach)

    p = sub.add_parser("correct", parents=[locked],
                       help="take single places away from a mention: they name somebody else")
    p.add_argument("--json-file", required=True,
                   help='[{"candidate_id", "places": [{"path", "line", "n", "person"}]}]')
    p.add_argument("--by", required=True, choices=("resolve", "person-add"))
    p.set_defaults(handler=cmd_correct)

    p = sub.add_parser("apply-known", parents=[locked], help="settle candidates a learned alias, a dismissal key or a standing verdict decides")
    p.add_argument("--by", required=True, choices=("lint",))
    p.set_defaults(handler=cmd_apply_known)

    p = sub.add_parser("index", parents=[common], help="write the people index for process sub-agents")
    p.add_argument("--json", action="store_true")
    p.add_argument("--out", required=True)
    p.set_defaults(handler=cmd_index)

    p = sub.add_parser("recognize", parents=[common], help="who a written name may be: exact, compatible, and ask, whom only the owner settles")
    p.add_argument("--name-display", required=True)
    p.add_argument("--surname")
    p.add_argument("--json", action="store_true")
    p.set_defaults(handler=cmd_recognize)

    p = sub.add_parser("candidate-id", parents=[common], help="the candidate id for a name in a record")
    p.add_argument("--record-id", required=True)
    p.add_argument("--created", required=True)
    p.add_argument("--name-display", required=True)
    p.add_argument("--ordinal", required=True, type=int)
    p.set_defaults(handler=cmd_candidate_id)

    p = sub.add_parser("profile-occurrences", parents=[common],
                       help="occurrences for the owner's «People who matter» table, not yet captured")
    p.add_argument("--profile", required=True)
    p.add_argument("--date", required=True)
    p.set_defaults(handler=cmd_profile_occurrences)

    p = sub.add_parser("link-mechanical", parents=[locked],
                       help="link candidates whose first name and surname settle it, never against an unlink")
    p.add_argument("--by", required=True, choices=("lint",))
    p.set_defaults(handler=cmd_link_mechanical)

    p = sub.add_parser("queue-plan", parents=[common],
                       help="which clusters reach the queue now, in which order, with what their texts need: "
                            "why each is a question and who else of that name is in its record")
    p.add_argument("--json", action="store_true")
    p.set_defaults(handler=cmd_queue_plan)

    p = sub.add_parser("scan-plan", parents=[common],
                       help="what lint needs a model for: clusters to create from, mentions to judge")
    p.add_argument("--json", action="store_true")
    p.set_defaults(handler=cmd_scan_plan)

    p = sub.add_parser("judge", parents=[locked],
                       help="write «same person?» verdicts: [{anchor, person, verdict, evidence}]")
    p.add_argument("--by", required=True, choices=("lint",))
    p.add_argument("--json-file", required=True)
    p.set_defaults(handler=cmd_judge)

    p = sub.add_parser("round-plan", parents=[common],
                       help="the next names to ask the owner about, each with every open mention and queue item")
    p.add_argument("--size", type=int, default=20)
    p.add_argument("--out", required=True, help="directory outside the base for one file per name")
    p.set_defaults(handler=cmd_round_plan)

    p = sub.add_parser("state", parents=[common], help="candidates, clusters, proposals and their statistics")
    p.add_argument("--candidate")
    p.add_argument("--json", action="store_true")
    p.set_defaults(handler=cmd_state)

    for name in ("link", "unlink"):
        p = sub.add_parser(name, parents=[locked], help=f"{name} two open candidates")
        p.add_argument("--candidate", required=True)
        p.add_argument("--target", required=True)
        p.add_argument("--by", required=True, choices=("lint", "resolve", "person-add"))
        p.add_argument("--role-conflict", required=True, choices=("true", "false"))
        p.add_argument("--evidence")
        p.set_defaults(handler=cmd_link)

    p = sub.add_parser("propose", parents=[locked], help="propose a person for an open candidate")
    p.add_argument("--candidate", required=True)
    p.add_argument("--person", required=True)
    p.add_argument("--basis", required=True, choices=("context",))
    p.add_argument("--by", required=True, choices=("process", "lint"))
    p.add_argument("--evidence", required=True)
    p.set_defaults(handler=cmd_propose)

    p = sub.add_parser("create-eligible", parents=[common], help="the auto-create rule for a cluster")
    p.add_argument("--anchor", required=True)
    p.set_defaults(handler=cmd_create_eligible)

    p = sub.add_parser("check", parents=[common], help="consistency classes")
    p.add_argument("--scope", required=True, choices=("all", "files"))
    p.add_argument("--files", nargs="*")
    p.add_argument("--registry-before")
    p.add_argument("--fail", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(handler=cmd_check)

    p = sub.add_parser("render-queue", parents=[common], help="write person-cluster items and archive closed ones; refuses a text silent about a namesake")
    p.add_argument("--lock", required=True, choices=("lint",))
    p.add_argument("--lock-token")
    p.add_argument("--texts-file", required=True)
    p.set_defaults(handler=cmd_render_queue)

    p = sub.add_parser("forget", parents=[common], help="remove a person the owner does not keep")
    p.add_argument("--lock", required=True, choices=("resolve",))
    p.add_argument("--lock-token")
    p.add_argument("--person", required=True)
    p.add_argument("--reason", required=True)
    p.set_defaults(handler=cmd_forget)

    p = sub.add_parser("match", parents=[common], help="open clusters that may be a person or a written name")
    who = p.add_mutually_exclusive_group(required=True)
    who.add_argument("--person")
    who.add_argument("--name-display")
    p.set_defaults(handler=cmd_match)

    p = sub.add_parser("place-markers", parents=[locked], help="place markers the model judged, add pending links")
    p.add_argument("--json-file", required=True)
    p.set_defaults(handler=cmd_place_markers)

    p = sub.add_parser("fix-people-values", parents=[common], help="repair people: values that name no identity")
    p.add_argument("--lock", required=True, choices=("lint",))
    p.add_argument("--lock-token")
    p.set_defaults(handler=cmd_fix_people_values)

    p = sub.add_parser("apply-pending", parents=[locked], help="finish decisions whose edits did not land")
    p.set_defaults(handler=cmd_apply_pending)

    p = sub.add_parser("recount", parents=[locked], help="rewrite Mentions and Last")
    p.set_defaults(handler=cmd_recount)
    return parser


def main(argv: list[str] | None = None) -> int:
    configure_std_streams()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = args.handler(args)
    except CoreError as exc:
        print(json.dumps({"error": exc.code, "message": exc.message, **exc.details},
                         ensure_ascii=False))
        return exc.exit_code
    except pl.PeopleError as exc:
        print(json.dumps({"error": exc.code, "message": str(exc), **exc.details},
                         ensure_ascii=False))
        return EXIT_DATA
    except CheckExit as exc:
        print(json.dumps(exc.result, ensure_ascii=False))
        return exc.exit_code
    # A plan is read by a model, page by page: one line of 80 KB cannot be paged.
    paged = args.handler in (cmd_scan_plan, cmd_queue_plan)
    print(json.dumps(result, ensure_ascii=False, indent=1 if paged else None))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
