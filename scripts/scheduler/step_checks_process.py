"""What proves the steps of `/minder:mem:process`; `step_checks.py` says how a check
is called and offers these functions to the registry.

The run's sources are chosen once, when the `start` phase is frozen, and kept in the
ledger under `taken`. Every later list follows from that choice: a look at the disk
would find the files already moved, and find a file delivered meanwhile.

What lies in the source folders and what an item is called is `source_items` of the
base; which delivery is a repeat of a processed one is `repeated_uploads`.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

from step_checks import (  # noqa: E402 — imported from the end of that module
    _FROM, _answer, _day, _manifest, _mode, _moment, _started, _state, _text, _written_at, engine,
)

# How many transcripts one run takes when nobody says otherwise. This is the number's
# one home: the skill takes the list this module froze.
DEFAULT_TRANSCRIPT_LIMIT = 12
LEFTOVER_DAYS = 7
FIXES_THAT_DEFER = 3
LOST_NAMED = 10

NOTE_FOLDERS = ("_records/meetings", "_records/observations", "1_projects", "2_areas",
                "3_resources", "4_archive")
SCAN_LISTS = ("people", "topics", "decisions", "actions")

_SOURCE_FIELD = re.compile(r"(?m)^source:[ \t]*(.+)$")
_NOISE_LINE = re.compile(r"SKIPPED \(noise\):[ \t]*(.+)")
_BATCH_ID = re.compile(r"(?<!\d)\d{8}-\d{6}(?!\d)")
_FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---", re.S)
_ISO_NAME = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T _](\d{2})[-:](\d{2})(?:[-:](\d{2}))?)?")
_SHORT_NAME = re.compile(r"^(\d{2})-(\d{2})(?!\d)")


# --- the choice --------------------------------------------------------------------------


def _named_at(path: Path, now: datetime) -> str:
    """When a recording was made, for sorting: its name first, then its file's clock."""
    name = path.parent.name if path.name.startswith("transcript") else path.stem
    match = _ISO_NAME.match(name)
    if match:
        return "".join(part or "00" for part in match.groups())
    match = _SHORT_NAME.match(name)
    if match:
        return f"{now.year}{match.group(1)}{match.group(2)}000000"
    try:
        return _written_at(path).strftime("%Y%m%d%H%M%S")
    except OSError:
        return "9" * 14


def _arrived_lately(ctx, files: list) -> set:
    """Those of `files` that reached `processed/` within the kept days.

    The commit that added a file says when. The file's own clock does not: a fresh
    clone writes every file anew. A file git does not have yet has just arrived.
    A commit a shallow clone ends on seems to add every file there was, so what it
    adds proves nothing; without a repository nothing can be proven either.
    """
    base = engine(ctx, "lint_scans_base")
    repo = base.repo_of(ctx.base)
    if repo is None or not files:
        return set()
    names = {unicodedata.normalize("NFC", path.resolve().relative_to(repo.resolve()).as_posix()): path
             for path in files}

    def ask(*args) -> str:
        done = base.run_git(repo, *args)
        return unicodedata.normalize("NFC", done.stdout) if done.returncode == 0 else ""

    where = (ctx.base / "_sources/processed").resolve().relative_to(repo.resolve()).as_posix()
    kept = set(ask("ls-tree", "-r", "-z", "--name-only", "HEAD", "--", where).split("\0"))
    late = {path for name, path in names.items() if name not in kept}
    if len(late) == len(files):
        return late
    shallow = Path(ask("rev-parse", "--git-path", "shallow").strip() or "shallow")
    boundary = set(_text(repo / shallow).split())
    since = ctx.now - timedelta(days=LEFTOVER_DAYS)
    # Without `--no-renames` a move out of the inbox is no arrival at all.
    log = ask("log", f"--since={since.isoformat()}", "--no-renames", "--diff-filter=A", "--name-only",
              "-z", "--format=%x01%H", "--", where)
    for part in log.split("\x01")[1:]:
        commit, *added = [word.strip("\n") for word in part.split("\0")]
        if commit.strip() not in boundary:
            late |= {names[name] for name in added if name in names}
    return late


def _limit(ctx) -> int | None:
    """How many transcripts this run may take; None for all of them."""
    if _mode(ctx, "reprocess") or _asked_files(ctx):
        return None
    given = [mode.partition("=")[2] for mode in ctx.ledger.get("mode", ()) if mode.startswith("limit=")]
    if not given:
        return DEFAULT_TRANSCRIPT_LIMIT
    return max(0, int(given[-1])) if re.fullmatch(r"-?\d+", given[-1].strip()) else None


def _asked_files(ctx) -> list:
    return [mode.partition("=")[2] for mode in ctx.ledger.get("mode", ()) if mode.startswith("file=")]


def process_sources_owed(ctx, step) -> list | None:
    """What this run takes. None under a corpus re-read, which takes no source but
    does owe its later steps."""
    ctx.ledger["start_commit"] = _git(ctx, "rev-parse", "--verify", "--quiet", "HEAD")
    if _mode(ctx, "dry-run"):
        return []
    if _mode(ctx, "reprocess-corpus"):
        return None if _corpus(ctx) else []
    si, uploads = engine(ctx, "source_items"), engine(ctx, "repeated_uploads")
    types = si.source_types(ctx.base)
    inbox, moved = si.lying(ctx.base, "inbox", types), si.lying(ctx.base, "processed", types)

    def metric(key) -> bool:
        return types[key[0]]["family"] == "metric-day"

    def by_age(found: dict) -> list:
        return sorted(found, key=lambda key: (_named_at(found[key], ctx.now), key))

    older, repeats = 0, []
    wanted = _asked_files(ctx)
    if wanted:
        # A path names that very file: the same name may lie in the other folder too.
        lie = {**{("processed", key): path for key, path in moved.items()},
               **{("inbox", key): path for key, path in inbox.items()}}
        named = {path: si.asked(path, lie) for path in wanted}
        unknown = [path for path, place in named.items() if place is None]
        if unknown:
            raise ValueError(f"no recording is read from there: {', '.join(unknown)}")
        chosen = by_age({place: lie[place] for place in named.values()})
    else:
        waiting, half = uploads.owed(ctx.base, types, inbox, moved)
        repeats = [*waiting, *half]
        left = {key: path for key, path in moved.items()
                if not metric(key) and key not in inbox and key not in half}
        known = si.accounted(ctx.base, set(left))
        left = {key: path for key, path in left.items() if key not in known}
        late = _arrived_lately(ctx, list(left.values()))
        lately = {key: path for key, path in left.items() if path in late}
        older = len(left) - len(lately)
        new = {key: path for key, path in inbox.items() if key not in waiting}
        queue = [("processed", key) for key in by_age(lately)] \
            + [("inbox", key) for key in by_age(new) if not metric(key)]
        chosen = [("inbox", key) for key in by_age(new) if metric(key)] + queue[:_limit(ctx)]

    items: dict = {}
    for place in chosen:
        area, key = place
        kind, name = key
        if metric(key):
            # Every device names its day the same way.
            items[f"{kind}/{name}"] = {"key": list(key), "metric": True, "area": area}
            continue
        entry = {"key": list(key), "metric": False, "area": area}
        if area == "inbox" and key in moved:
            # It will move beside the item that has the name, under a name of its own.
            entry["beside"] = [each[1] for each in uploads.copies(key, moved)]
        items[_free(items, name, kind, area)] = entry
    for key in repeats:
        entry = {"key": list(key), "metric": False, "repeat": True}
        if key in inbox:
            entry["beside"] = [each[1] for each in uploads.copies(key, moved)]
        items[_free(items, key[1], key[0], "inbox")] = entry
    if repeats:
        print(f"repeated uploads: {', '.join(name for _, name in repeats)}\n"
              f"  settle them first: {uploads.COMMAND}")
    ctx.ledger["taken"] = {"items": items, "older": older}
    return list(items)


def _free(items: dict, name: str, kind: str, area: str) -> str:
    """An id no other item of the run has."""
    held = {each.casefold() for each in items}      # an id becomes the name of a file
    return next(each for each in (str(name), f"{name}@{kind}", f"{name}@{kind}@{area}") if each.casefold() not in held)


def _taken(ctx) -> dict:
    return (ctx.ledger.get("taken") or {}).get("items") or {}


def _transcripts(ctx) -> dict:
    """id -> (source type, name) of the transcripts this run reads, by the name each
    has now. A repeat is not among them: nothing is read from it."""
    entries = {item: entry for item, entry in _taken(ctx).items() if not entry["metric"] and not entry.get("repeat")}
    moved = _in_processed(ctx) if any("beside" in entry for entry in entries.values()) else {}
    return {item: _key_now(ctx, entry, moved) for item, entry in entries.items()}


def _in_processed(ctx) -> dict:
    si = engine(ctx, "source_items")
    return si.lying(ctx.base, "processed", si.source_types(ctx.base))


def _key_now(ctx, entry: dict, moved: dict) -> tuple:
    """An item whose name was taken in `processed/` is there under the `__again-` name
    that was not there when the run began; until then it has its own."""
    key = engine(ctx, "source_items").key(*entry["key"])
    if "beside" not in entry:
        return key
    return next(iter(engine(ctx, "repeated_uploads").copies(key, moved, entry["beside"])), key)


def _corpus(ctx) -> list:
    """The notes a corpus re-read goes over."""
    modes = dict(mode.partition("=")[::2] for mode in ctx.ledger.get("mode", ()))
    limit = modes.get("corpus-limit")
    return engine(ctx, "_common").select_reprocess_corpus_files(
        ctx.base, modes.get("scope") or "all", max(0, int(limit)) if limit else None)


def _git(ctx, *args) -> str:
    """What git answers in the state folder; empty when it has no answer."""
    done = engine(ctx, "lint_scans_base").run_git(_state(ctx), *args)
    return done.stdout.strip() if done.returncode == 0 else ""



def _lost_rows(ctx) -> str:
    """The sources whose row the commit this run began on has and the file has not.
    A row is a source's, by its key: a path written another way is the same row."""
    # A ledger that names no commit: the last one made before the run began.
    commit = ctx.ledger.get("start_commit") \
        or _git(ctx, "rev-list", "-1", f"--before={ctx.ledger['started_at']}", "HEAD")
    if not commit:
        return ""
    was = _git(ctx, "show", f"{commit}:./PROCESSED.md")
    if not was and _git(ctx, "ls-tree", "--name-only", commit, "--", "PROCESSED.md"):
        raise ValueError(f"PROCESSED.md of commit {commit[:12]} cannot be read")
    listed = engine(ctx, "source_items").listed
    lost = sorted(listed(was) - listed(_text(_state(ctx) / "PROCESSED.md")))
    if not lost:
        return ""
    named = ", ".join("/".join(key) for key in lost[:LOST_NAMED])
    return (f"PROCESSED.md lost the rows of {len(lost)} source(s): {named}"
            f"{', …' if len(lost) > LOST_NAMED else ''}; put them back from commit {commit[:12]}")


def process_sources(ctx, step) -> dict:
    answer, lost = _sources_taken(ctx), _lost_rows(ctx)
    return _answer("failed", "; ".join(filter(None, [lost, answer["detail"]])), answer["items"]) if lost else answer


def _sources_taken(ctx) -> dict:
    if ctx.ledger.get("taken") is None:
        if _mode(ctx, "reprocess-corpus"):
            return _answer("done", "a corpus re-read takes no source; its notes are owed by the matcher")
        return _answer("nothing", "a dry run takes nothing")
    older = ctx.ledger["taken"]["older"]
    said = f"{older} older file(s) in processed/ are in no list and cited by no note" if older else ""
    si, uploads = engine(ctx, "source_items"), engine(ctx, "repeated_uploads")
    listed = si.listed(_text(_state(ctx) / "PROCESSED.md"))
    for _, manifest in _batch_manifests(ctx):
        for entry in manifest.get("sources_processed") or ():
            listed |= si.keys(str(entry.get("path") if isinstance(entry, dict) else entry))
    types = si.source_types(ctx.base)
    waiting, moved = si.lying(ctx.base, "inbox", types), si.lying(ctx.base, "processed", types)
    half = uploads.owed(ctx.base, types, {}, moved)[1]
    # In the very case: another item, of the same name in another one, may still wait.
    spelled = [[kind, str(name)] for kind, name in waiting]
    items = {}
    for item, entry in _taken(ctx).items():
        if entry.get("repeat"):
            key = si.key(*entry["key"])
            # A copy that lay there when the run began is of an earlier delivery.
            mine = uploads.copies(key, moved, entry["beside"]) if "beside" in entry \
                else [each for each in moved if each == key]
            if mine and not set(mine) & set(half):
                items[item] = _answer("done", "a repeat, moved aside")
            elif mine or key in waiting:
                items[item] = _answer("failed", f"a repeated upload is not settled: {uploads.COMMAND}")
            else:
                items[item] = _answer("failed", "a repeated upload is gone, and no copy of it lies in processed/")
            continue
        key = _key_now(ctx, entry, moved)
        if entry.get("area") != "processed" and entry["key"] in spelled:
            items[item] = _answer("failed", "still in the inbox")
        elif "beside" in entry and key == si.key(*entry["key"]):
            items[item] = _answer("failed", "its name is taken in processed/, and it lies there under no other")
        elif key in listed or (entry["metric"] and key in moved):
            items[item] = _answer("done")
        else:
            items[item] = _answer("failed", "neither in PROCESSED.md nor in the batch manifest")
    return _answer("done" if items else "nothing", said or ("" if items else "nothing was waiting"), items)


# --- the files of the sub-agents ------------------------------------------------------------


def not_reprocess_corpus(ctx, step) -> tuple:
    if _mode(ctx, "reprocess-corpus"):
        return False, "a corpus re-read extracts nothing new"
    return True, ""


def _summed(items: dict, empty: str) -> dict:
    """One status for a step out of its items."""
    if not items:
        return _answer("nothing", empty)
    seen = {item["status"] for item in items.values()}
    status = next((s for s in ("failed", "degraded", "done") if s in seen), "nothing")
    return _answer(status, items=items)


def _sub_agent_file(ctx, step: dict, item: str) -> tuple:
    """(what the sub-agent wrote, why it does not count)."""
    path = ctx.root / ".scheduler-state/steps/process" / ctx.ledger["run_id"] / step["id"] / f"{item}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}, "no file of this run"
    except (OSError, ValueError):
        return {}, "its file is not readable JSON"
    return (data, "") if isinstance(data, dict) else ({}, "its file holds no JSON object")


def _log_entries(ctx) -> list:
    """This run's entries of log_process.md: a batch id not older than its start."""
    entries = re.split(r"(?m)^(?=## )", _text(_state(ctx) / "log_process.md"))
    return [entry for entry in entries if entry.startswith("## ") and _batch_ids(ctx, entry)]


def _batch_ids(ctx, text: str) -> set:
    return {found for found in _BATCH_ID.findall(text) if (_batch_moment(found) or _never) >= _started(ctx)}


_never = datetime.min.replace(tzinfo=timezone.utc)


def _batch_moment(batch: str) -> datetime | None:
    try:
        return datetime.strptime(batch, _FROM).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _noise(ctx) -> set:
    """Sources this run found to hold no speech, and said why."""
    keys = engine(ctx, "source_items").keys
    return set().union(*(keys(line) for entry in _log_entries(ctx)
                         for line in _NOISE_LINE.findall(entry)), set())


def self_review_owed(ctx, step) -> list:
    return list(_transcripts(ctx))


def self_review(ctx, step) -> dict:
    noise, items = _noise(ctx), {}
    for item, key in _transcripts(ctx).items():
        if key in noise:
            items[item] = _answer("nothing", "noise")
            continue
        review, why = _sub_agent_file(ctx, step, item)
        lists = review.get("coverage_manifest")
        lists = lists if isinstance(lists, dict) else {}
        absent = [name for name in SCAN_LISTS if not isinstance(lists.get(name), list)]
        if not isinstance(review.get("fixes_applied"), list):
            absent.append("fixes_applied")
        why = why or (f"its file has no list of {', '.join(absent)}" if absent else "")
        items[item] = _answer("failed", why) if why else _answer("done")
    return _summed(items, "no transcript in this run")


def concept_matcher_owed(ctx, step) -> list:
    if _mode(ctx, "reprocess-corpus"):
        return list(_corpus_notes(ctx))
    return list(_transcripts(ctx))


def _corpus_notes(ctx) -> dict:
    common = engine(ctx, "_common")
    out = {}
    for path in _corpus(ctx):
        fields = common.read_frontmatter(path)[0]
        out[str(fields.get("id") or path.stem)] = fields
    return out


def concept_matcher(ctx, step) -> dict:
    if _mode(ctx, "reprocess-corpus"):
        noise, notes = set(), {item: [fields] for item, fields in _corpus_notes(ctx).items()}
        owed = {item: None for item in (ctx.ledger["owed"].get(step["id"]) or {}).get("items") or ()}
        empty = "the corpus is empty"
    else:
        noise, owed, notes = _noise(ctx), _transcripts(ctx), {}
        for note in _run_notes(ctx):
            notes.setdefault(note["item"], []).append(note["fields"])
        empty = "no transcript in this run"
    items = {}
    for item, key in owed.items():
        if key in noise:
            items[item] = _answer("nothing", "noise")
            continue
        verdict, why = _sub_agent_file(ctx, step, item)
        items[item] = _answer("failed", why) if why else _matched(ctx, verdict, notes.get(item, ()))
    return _summed(items, empty)


def _matched(ctx, verdict: dict, notes) -> dict:
    """The matcher's answer against what was written into the notes."""
    normal = engine(ctx, "_common").normalize_concept_name

    def names(values) -> set:
        return {normal(str(value)) for value in values if value} - {None}

    written = set().union(*(names(_as_list(fields.get("concepts"))) for fields in notes), set())
    if verdict.get("fallback") is True:
        return _answer("degraded", f"the matcher fell back: {verdict.get('reason') or 'no reason given'}")
    if verdict.get("no_candidates") is True:
        return _answer("failed", f"no candidates by its file, yet the notes carry {_some(written)}") \
            if written else _answer("nothing", "no concept candidates")
    kept, new = verdict.get("concepts"), verdict.get("new_concepts")
    if not isinstance(kept, list) or not isinstance(new, list):
        return _answer("failed", "its file is not in the matcher's output format")
    stray = written - names(kept) - names(each.get("name") for each in new if isinstance(each, dict))
    return _answer("failed", f"the matcher never returned {_some(stray)}") if stray else _answer("done")


def _some(names) -> str:
    names = sorted(names)
    return ", ".join(names[:5]) + (f" and {len(names) - 5} more" if len(names) > 5 else "")


def _as_list(value) -> list:
    return value if isinstance(value, list) else [value] if value else []


def _run_notes(ctx) -> list:
    """Records and notes made from the transcripts of this run."""
    common, si = engine(ctx, "_common"), engine(ctx, "source_items")
    items = {key: item for item, key in _transcripts(ctx).items()}
    out = []
    for path in si.notes(ctx.base, NOTE_FOLDERS) if items else ():
        head = _FRONTMATTER.match(_text(path))
        named = _SOURCE_FIELD.search(head.group(1)) if head else None
        item = next((items[key] for key in si.keys(named.group(1)) if key in items), None) if named else None
        parsed = common.read_frontmatter(path) if item else None
        if parsed:
            out.append({"item": item, "id": str(parsed[0].get("id") or path.stem), "fields": parsed[0],
                        "record": parsed[0].get("layer") == "record"})
    return out


# --- decisions against the constitution --------------------------------------------------------


def _reviews(ctx) -> list:
    step = {"id": "self-review"}
    return [_sub_agent_file(ctx, step, item)[0] for item in _transcripts(ctx)]


def _to_align(ctx) -> list:
    """The decision notes of this run and the observations its self-reviews listed."""
    found = {note["id"] for note in _run_notes(ctx)
             if not note["record"] and "decision" in _as_list(note["fields"].get("types"))}
    for review in _reviews(ctx):
        found |= {Path(str(path)).stem for path in _as_list(review.get("tradeoff_framing_records"))}
    return sorted(found)


def decision_alignment_owed(ctx, step) -> list:
    return _to_align(ctx)


def decision_alignment(ctx, step) -> dict:
    """A deferral is nobody's claim: it follows from how much the self-review of that
    note had to correct."""
    checked = _checked(ctx)
    fixes: dict = {}
    for review in _reviews(ctx):
        for fix in _as_list(review.get("fixes_applied")):
            if isinstance(fix, dict) and fix.get("target_note_id"):
                fixes.setdefault(Path(str(fix["target_note_id"])).stem, []).append(str(fix.get("type", "")))

    def of(note: str) -> dict:
        if note in checked:
            return _answer("done") if checked[note] == "ok" else _answer("degraded", f"the check ended {checked[note]}")
        kinds = fixes.get(note, [])
        if len(kinds) >= FIXES_THAT_DEFER or any("HALLUCINATED" in kind.upper() for kind in kinds):
            return _answer("done", f"deferred: {len(kinds)} fix(es)")
        return _answer("failed", "neither checked in this run nor deferred")

    frozen = (ctx.ledger["owed"].get(step["id"]) or {}).get("items") or []
    now = _to_align(ctx)
    unseen = [note for note in now if note not in frozen and of(note)["status"] == "failed"]
    items = {note: of(note) for note in frozen}
    if unseen:
        what = "dead-selector: nothing was listed" if not frozen else "not in the list"
        return _answer("failed", f"{what}, and {_some(unseen)} ask for a check", items)
    return _summed(items or {note: of(note) for note in now}, "no decision in this run")


def _checked(ctx) -> dict:
    """note -> status of its constitution check in this run."""
    out = {}
    for line in _text(_state(ctx) / "check-decision-runs.jsonl").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict) or row.get("kind") != "run":
            continue
        moment = _moment(str(row.get("run_at") or ""))
        if moment and moment >= _started(ctx):
            ref = engine(ctx, "lint_scans_base").link_target(str(row.get("record_ref") or "").strip("[]"))
            out[ref] = str(row.get("status"))
    return out


# --- what the run says about itself ---------------------------------------------------------------


def _took_nothing(ctx) -> bool:
    return (ctx.ledger["owed"].get("sources") or {}).get("items") == []


def process_logged(ctx, step) -> dict:
    if _log_entries(ctx):
        return _answer("done")
    if _took_nothing(ctx):
        return _answer("nothing", "nothing was processed")
    return _answer("failed", "log_process.md has no entry with a batch id of this run")


def _batch_manifests(ctx) -> list:
    """(batch id, manifest) of the process batches made since the run began."""
    found = []
    for path in sorted((_state(ctx) / "batches").glob("*-process.json")):
        batch = path.name[:-len("-process.json")]
        manifest = _manifest(path) if _batch_ids(ctx, batch) else {}
        if manifest.get("processor") == "minder:mem:process":
            found.append((batch, manifest))
    return found


def batch_artefacts(ctx, step) -> dict:
    manifests = {batch for batch, _ in _batch_manifests(ctx)}
    reports = {path.name[:-len("-process.md")] for path in (_state(ctx) / "batches").glob("*-process.md")
               if _batch_ids(ctx, path.name)}
    rows = {batch for line in _text(_state(ctx) / "BATCH_LOG.md").splitlines() if line.startswith("|")
            for batch in _batch_ids(ctx, line.split("|")[1])}
    kinds = (("manifest", manifests), ("report", reports), ("BATCH_LOG row", rows))
    absent = [([name for name, have in kinds if batch not in have], batch)
              for batch in sorted(manifests | reports | rows)]
    if not absent:
        if _taken(ctx) and all(entry.get("repeat") for entry in _taken(ctx).values()):
            return _answer("nothing", "only repeated uploads, and they make no batch")
        return _answer("nothing", "nothing was processed") if _took_nothing(ctx) \
            else _answer("failed", "no manifest, no report and no BATCH_LOG row of this run")
    missing, batch = min(absent, key=lambda each: len(each[0]))
    return _answer("failed", f"batch {batch} has no {' and no '.join(missing)}") if missing \
        else _answer("done", batch)
