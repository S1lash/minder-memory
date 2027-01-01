"""What the lint checks read: every note once, and the few state files beside them.

`lint_scans.py` runs some thirty checks over the same several thousand files.
Each check asking the disk for itself would read a large base thirty times, so
the base is read here once and the checks only look at the result. A repair
writes through `Base.rewrite`, which keeps the copy in memory and the file the
same.
"""

from __future__ import annotations

import hashlib
import json
import os
import posixpath
import re
import subprocess
import threading
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from functools import cached_property
from pathlib import Path

import yaml

import people_core as core
import people_lib as pl
import standing_items
from _common import fenced_lines, parse_project_registry, table_cells

# The C loader reads the same YAML several times faster; not every build has it.
_Loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

STATE = "_system/state/"
THREADS_REL = STATE + "OPEN_THREADS.md"
LOG_REL = STATE + "log_lint.md"
CANDIDATES_REL = STATE + "principle-candidates.jsonl"
TASKS_REL = "_system/TASKS.md"
PROCESSED_REL = STATE + "PROCESSED.md"
PROJECTS_REL = "1_projects/PROJECTS.md"
PEOPLE_REL = "3_resources/people/PEOPLE.md"
JOURNAL_REL = STATE + "lint-judgements.jsonl"
HUBS_DIR = "5_meta/mocs/"

FETCH_SECONDS = 120

RECORD, KNOWLEDGE, HUB, PERSON = "record", "knowledge", "hub", "person"
METRIC, PRINCIPLE, POST = "metric", "principle", "post"

_FM_RE = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.DOTALL)
_LINK_RE = re.compile(r"\[\[([^\[\]\n]+?)\]\]")
_INLINE_CODE_RE = re.compile(r"(`+)(?!`).+?(?<!`)\1(?!`)")
_DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_ID_DAY_RE = re.compile(r"(?<!\d)(20\d{2})-?([01]\d)-?([0-3]\d)(?!\d)")
_THREAD_RE = re.compile(r"^###\s+`?([^\s:`]+)`?\s*:?\s*(.*)$")
_BATCH_RE = re.compile(r"\d{8}-\d{6}(?:-\d+)?")
_WORD_SPLIT_RE = re.compile(r"[\s|`,;\[\]()]+")
_THREAD_FIELD_RE = re.compile(r"^\s*(?:[-*]\s+)?\**([A-Za-z][A-Za-z _-]*?)\**:\**\s*(.*)$")


# --- days --------------------------------------------------------------------


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def day_of(value) -> date | None:
    """The calendar day in a frontmatter value, a field line or an id."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    m = _DAY_RE.search(str(value or ""))
    if m is None:
        return None
    try:
        return date.fromisoformat(m.group(0))
    except ValueError:
        return None


def day_in_id(name: str) -> date | None:
    m = _ID_DAY_RE.search(name)
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None
    except ValueError:
        return None


def moment_of(text) -> datetime | None:
    if isinstance(text, datetime):
        return text if text.tzinfo else text.replace(tzinfo=timezone.utc)
    try:
        value = datetime.fromisoformat(str(text).strip().strip("'\"").replace("Z", "+00:00"))
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def batch_moment(batch_id: str) -> datetime | None:
    m = re.match(r"(\d{8})-(\d{6})", batch_id)
    try:
        return datetime.strptime("".join(m.groups()), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc) if m else None
    except ValueError:
        return None


# --- links ---------------------------------------------------------------------


def norm(name: str) -> str:
    """A name with case and whitespace put aside: how two spellings are compared."""
    return "".join(unicodedata.normalize("NFC", name).casefold().split())


_LINK_PARTS_RE = re.compile(r"""(?P<before>\s*(?:[^|#]*[/\\](?=[^/\\|#]*[^/\\|#\s]))?\s*)
                                (?P<name>[^|#/\\]*?)
                                (?P<after>(?:\.md)?[\s/\\]*(?:[|#].*)?)\Z""", re.X | re.S)


def link_parts(raw: str) -> tuple:
    """(folder, name, the rest) of the inside of a link, together the inside again:
    the `.md` some links carry, the anchor and the label are the rest."""
    m = _LINK_PARTS_RE.match(raw)
    return (m.group("before"), m.group("name"), m.group("after")) if m else ("", raw, "")


def link_target(raw: str) -> str:
    """The name a link points at."""
    return unicodedata.normalize("NFC", link_parts(raw)[1]).strip()


def link_folder(raw: str) -> str:
    """The folder a link names, "" when it names none."""
    return unicodedata.normalize("NFC", link_parts(raw)[0]).replace("\\", "/").strip("/ ")


def _within(inside: str, folder: str) -> bool:
    """Whether the folder a link names is this one: the end of its path, or, with a
    slash before it, all of it."""
    named = norm(folder.strip("/"))
    if folder.startswith("/"):
        return inside == "/" + named
    return not named or inside.endswith("/" + named)


def folder_from(note: "Note", folder: str) -> str:
    """The folder a link of this note names: a way up or down that starts with a dot
    begins at the note and is given whole, from the base."""
    if folder.partition("/")[0] not in (".", ".."):
        return folder
    way = posixpath.normpath(posixpath.join(posixpath.dirname(note.rel), folder))
    return "/" if way == "." else "/" + way


def code_free_lines(text: str):
    """(index, line, inline-code spans) of the lines outside fenced blocks."""
    lines = text.split("\n")
    fenced = fenced_lines(lines) if "```" in text or "~~~" in text else None
    for i, line in enumerate(lines):
        if fenced and fenced[i]:
            continue
        yield i, line, [m.span() for m in _INLINE_CODE_RE.finditer(line)] if "`" in line else ()


def links_in(text: str) -> list:
    """Raw insides of every wikilink outside code, in order."""
    if "[[" not in text:
        return []
    out = []
    for _, line, code in code_free_lines(text):
        if "[[" in line:
            out += [m.group(1) for m in _LINK_RE.finditer(line)
                    if not any(a <= m.start() < b for a, b in code)]
    return out


def replace_links(text: str, renames: dict) -> str:
    """`text` with the name of each link in `renames` — (folder, name) -> new name —
    replaced; folder, extension, anchor, label and code stay as they are."""
    lines = text.split("\n")
    for i, line, code in list(code_free_lines(text)):
        if "[[" not in line:
            continue

        def swap(m, code=code):
            raw = m.group(1)
            new = renames.get((link_folder(raw), link_target(raw)))
            if new is None or any(a <= m.start() < b for a, b in code):
                return m.group(0)
            before, _, after = link_parts(raw)
            return f"[[{before}{new}{after}]]"

        lines[i] = _LINK_RE.sub(swap, line)
    return "\n".join(lines)


def digest(*texts: str) -> str:
    """The state of what somebody judged, to tell whether it still reads the same."""
    return hashlib.sha1("\0".join(t.replace("\r\n", "\n") for t in texts).encode("utf-8")).hexdigest()[:16]


# --- notes -----------------------------------------------------------------------


@dataclass
class Note:
    rel: str
    kind: str
    text: str                       # LF only; `crlf` says how the file is written
    crlf: bool = False
    fm: dict | None = None
    body: str = ""
    links: list = field(default_factory=list)   # raw link insides
    targets: set = field(default_factory=set)   # their names, normalised

    @property
    def stem(self) -> str:
        return unicodedata.normalize("NFC", Path(self.rel).stem)

    @property
    def id(self) -> str:
        return str((self.fm or {}).get("id") or self.stem)

    @property
    def archived(self) -> bool:
        return self.rel.startswith("4_archive/")

    @property
    def created(self) -> date | None:
        return day_of((self.fm or {}).get("created")) or day_in_id(self.stem)

    @property
    def modified(self) -> date | None:
        return day_of((self.fm or {}).get("modified")) or self.created

    def get(self, key: str):
        return (self.fm or {}).get(key)

    def items(self, key: str) -> list:
        value = self.get(key)
        return [str(v) for v in value if v is not None] if isinstance(value, list) \
            else [value] if isinstance(value, str) and value else []

    def parse(self) -> None:
        m = _FM_RE.match(self.text)
        self.fm, self.body = None, self.text[m.end():] if m else self.text
        if m:
            try:
                loaded = yaml.load(m.group(1), Loader=_Loader)
            except (yaml.YAMLError, ValueError):
                loaded = None
            self.fm = loaded if isinstance(loaded, dict) else None
        self.links = links_in(self.text)
        self.targets = {norm(link_target(raw)) for raw in self.links}


def kind_of(rel: str) -> str | None:
    """Which layer a file belongs to by where it lies; None for a file that is
    not a note (a manual, a template, a registry)."""
    parts = rel.split("/")
    name, top = parts[-1], parts[0]
    if name == "README.md" or name.endswith(".template.md") or rel in (PROJECTS_REL, PEOPLE_REL):
        return None
    if top == "_records":
        return RECORD if len(parts) > 2 and parts[1] in ("meetings", "observations") else METRIC
    if top == "0_constitution":
        return PRINCIPLE if len(parts) > 2 and parts[1] in ("axiom", "principle", "rule") else None
    if top == "6_posts":
        return POST
    if top == "5_meta":
        return HUB if rel.startswith(HUBS_DIR) else None
    if top in ("1_projects", "2_areas", "3_resources", "4_archive"):
        if rel.startswith("3_resources/people/") or (top == "4_archive" and "people" in parts[1:-1]):
            return PERSON
        return HUB if top == "4_archive" and name.startswith("hub-") else KNOWLEDGE
    return None


@dataclass
class Thread:
    id: str
    title: str
    lines: list
    fields: dict

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    @property
    def fingerprint(self) -> str:
        """Tells whether the entry still reads as it did; the space and the rule
        between two entries belong to neither."""
        said = "\n".join([self.title, *(line.rstrip() for line in self.lines)]).rstrip("-\n")
        return hashlib.sha1(said.encode("utf-8")).hexdigest()[:12]

    @property
    def since(self) -> date | None:
        return day_of(self.fields.get("since")) or day_in_id(self.id)


class Base:
    """One base as it stood when the run began, plus what the run repaired."""

    def __init__(self, root: Path, notes: bool = True):
        """`notes=False` for a command that needs only the state files."""
        self.root = Path(root).resolve()
        self.now = utc_now()
        self.today = self.now.date()
        self.notes: list = []
        self.names: dict = {}            # every file and folder name of the base -> the folders it is in
        self._files: dict = {}           # normalised file name -> notes
        self._deepening = threading.Lock()
        self._undeepened: str | None = None
        if notes:
            self._walk()

    def _walk(self) -> None:
        for folder, dirs, files in os.walk(str(self.root)):
            dirs[:] = sorted(d for d in dirs if d not in (".git", "__pycache__", "node_modules"))
            here = Path(folder).relative_to(self.root).as_posix()
            inside = "/" + norm("" if here == "." else here)
            for name in dirs:
                self._named(unicodedata.normalize("NFC", name), inside)
            for name in sorted(files):
                plain = unicodedata.normalize("NFC", name)
                self._named(plain, inside)
                self._named(plain.rsplit(".", 1)[0], inside)
                rel = name if here == "." else f"{here}/{name}"
                kind = kind_of(rel) if name.endswith(".md") else None
                if kind is None:
                    continue
                try:
                    raw = (self.root / rel).read_bytes().decode("utf-8")
                except (OSError, UnicodeDecodeError):
                    raw = ""
                note = Note(rel, kind, raw.replace("\r\n", "\n"), "\r\n" in raw)
                note.parse()
                self.notes.append(note)
                self._files.setdefault(norm(note.stem), []).append(note)

    # reading

    def text(self, rel: str) -> str:
        path = self.root / rel
        return pl._read_text(path) if path.is_file() else ""

    def of(self, *kinds: str) -> list:
        return [n for n in self.notes if n.kind in kinds]

    def named_in(self, note: Note) -> bool:
        """Whether anything but the note itself links to it."""
        return any(self._linked.get(name, 0) > (name in note.targets) for name in {norm(note.stem), norm(note.id)})

    @cached_property
    def _linked(self) -> Counter:
        out = Counter(name for note in self.notes for name in note.targets)
        active, resolved = self.threads
        for thread in active + resolved:
            out.update({norm(link_target(raw)) for raw in links_in(thread.text)}
                       | {norm(link_target(word)) for word in _WORD_SPLIT_RE.split(thread.fields.get("source", ""))})
        out.update({norm(link_target(raw)) for raw in links_in(self.text(THREADS_REL))})
        return out

    @cached_property
    def processed(self) -> set:
        """Names of the files `PROCESSED.md` says a source became."""
        return {norm(link_target(word)) for word in _WORD_SPLIT_RE.split(self.text(PROCESSED_REL))
                if word.endswith(".md")}

    @cached_property
    def by_name(self) -> dict:
        """Normalised name -> notes that carry it, as a file name or as an id: the
        constitution's files are numbered, its links name ids."""
        out: dict = {}
        for note in self.notes:
            for name in {norm(note.stem), norm(note.id)}:
                out.setdefault(name, []).append(note)
        return out

    def _named(self, name: str, inside: str) -> None:
        self.names.setdefault(name, set()).add(inside)

    def holds(self, folder: str, target: str) -> bool:
        """Whether a file or folder of exactly this name is where the link says."""
        return any(_within(inside, folder) for inside in self.names.get(target, ()))

    def fitting(self, folder: str, target: str) -> list:
        """Notes a misspelt link may mean: those in the folder it names, or, when it
        names none, wherever they are."""
        return [n for n in self._files.get(norm(target), [])
                if _within("/" + norm(n.rel.rpartition("/")[0]), folder)]

    @cached_property
    def known_ids(self) -> set:
        """What a link may name without there being a file of that name: a note's
        id, a thread, a project of the registry."""
        active, resolved = self.threads
        return ({n.id for n in self.notes} | {t.id for t in active + resolved}
                | set(parse_project_registry(self.root)))

    @cached_property
    def threads(self) -> tuple:
        """(active, resolved) threads of OPEN_THREADS.md."""
        text = self.text(THREADS_REL)
        lines = text.split("\n")
        fenced = fenced_lines(lines)
        groups: dict = {"active": [], "resolved": []}
        section, current = None, None
        for i, line in enumerate(lines):
            if not fenced[i] and line.startswith("## "):
                head = line[3:].strip().lower()
                section = next((g for g in groups if head.startswith(g)), None)
                current = None
                continue
            m = None if fenced[i] else _THREAD_RE.match(line)
            if m and section:
                current = Thread(m.group(1), m.group(2).strip(), [], {})
                groups[section].append(current)
            elif current is not None:
                current.lines.append(line)
                f = _THREAD_FIELD_RE.match(line)
                if f:
                    current.fields.setdefault(f.group(1).strip().lower(), f.group(2).strip())
        return groups["active"], groups["resolved"]

    @cached_property
    def threads_unread(self) -> str:
        """Why no open thread is seen in a file that is not empty of them; "" when there
        is nothing to see. Read as plain text, for a reader gone blind cannot be asked
        about itself."""
        text = self.text(THREADS_REL)
        if self.threads[0] or not text.strip():
            return ""
        active = re.search(r"(?ims)^## active\b[^\n]*\n(.*?)(?=^## |\Z)", text)
        if active is None:
            return f"dead-selector: {THREADS_REL} has text and no section of active threads"
        hidden = len(re.findall(r"(?m)^### +\S", active.group(1)))
        return f"dead-selector: {hidden} active thread(s) of {THREADS_REL} cannot be read" if hidden else ""

    @cached_property
    def queue(self) -> list:
        return standing_items.items_of(self.root)

    @cached_property
    def archive(self) -> list:
        return standing_items.parse(self.text(core.ARCHIVE_REL), archive=True)

    @cached_property
    def suppressed(self) -> set:
        return standing_items.suppressed(self.root)

    def covered(self, kind: str, subject: str) -> bool:
        """Whether the owner is already asked about it one by one, or asked not to be."""
        subject = standing_items.plain(subject)
        return (kind, subject) in self.suppressed or subject in self._asked.get(kind, ())

    @cached_property
    def _asked(self) -> dict:
        out: dict = {}
        for item in self.queue:
            if not item.resolved and item.span is None:
                # An item written by hand often names several things in its text.
                out.setdefault(item.type, set()).update(
                    {item.subject}, _WORD_SPLIT_RE.split(" ".join(item.lines)))
        return out

    def answered(self, kind: str, *subjects: str) -> date | None:
        """The day the owner last answered an item of this type about one of these."""
        return max((self._answers[kind, plain] for plain in map(standing_items.plain, subjects)
                    if (kind, plain) in self._answers), default=None)

    @cached_property
    def _answers(self) -> dict:
        """An item a program archived by itself is nobody's answer, and one put off until
        a day is none after that day. An answer that names no date is as old as the
        question it stands under."""
        out: dict = {}
        for item in self.queue + self.archive:
            if not item.resolved or standing_items.CLOSED_HERE in item.lines or standing_items.put_off_until(item):
                continue
            when = day_of(item.fields.get("Resolution-date")) or max(
                filter(None, (day_of(item.fields.get("As of")), day_of(item.lines[0]))), default=None)
            if when is None:
                continue
            for kind in {item.type, item.fields.get("Original-type", "").strip("`")}:
                for subject in {item.subject, standing_items.plain(item.fields.get("Original-subject", ""))}:
                    out[kind, subject] = max(when, out.get((kind, subject), when))
        return out

    def standing(self, kind: str) -> list:
        """The open items of a type that a program wrote."""
        return [i for i in self.queue if not i.resolved and i.span and i.type == kind]

    @cached_property
    def judgements(self) -> dict:
        """(check, name) -> the newest row the journal has about it. By its moment: a
        merge of two devices may put an older line last."""
        rows = sorted(self.jsonl(JOURNAL_REL), key=lambda r: str(r.get("at") or ""))
        return {(str(r.get("scan")), str(r.get("subject"))): r for r in rows}

    def remember(self, rows: list) -> None:
        """Add rows to the journal. Nothing that is there is read back or written again:
        two devices append to this file, and a line cut off by one of them is not ours
        to mend."""
        if not rows:
            return
        path = self.root / JOURNAL_REL
        path.parent.mkdir(parents=True, exist_ok=True)
        at = utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")
        text = "".join(json.dumps({**row, "at": at}, ensure_ascii=False) + "\n" for row in rows)
        with path.open("ab+") as handle:
            if handle.tell():
                handle.seek(-1, os.SEEK_END)
                text = text if handle.read(1) == b"\n" else "\n" + text
            handle.write(text.encode("utf-8"))

    def jsonl(self, rel: str) -> list:
        path = self.root / rel
        rows = []
        for line in (path.read_text(encoding="utf-8", errors="replace").split("\n") if path.is_file() else ()):
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                rows.append(row)
        return rows

    def manifests(self, processor: str, since: datetime) -> list:
        """(moment, document) of the batch manifests of one pipeline."""
        out = []
        folder = self.root / STATE / "batches"
        for path in sorted(folder.glob(f"*-{processor}.json")) if folder.is_dir() else ():
            at = batch_moment(path.name)
            if at is None or at < since:
                continue
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(doc, dict):
                out.append((at, doc))
        return out

    # git

    @cached_property
    def repo(self) -> Path | None:
        return repo_of(self.root)

    @property
    def shallow(self) -> bool:
        return run_git(self.root, "rev-parse", "--is-shallow-repository").stdout.strip() == "true"

    def deepen(self) -> str:
        """Bring the whole history here; "" when it is, git's reason when it is not.

        The one place that does it, and it comes before anything reads the past: the
        oldest commit of a short clone reads as the day every file was written. A
        network that hangs is waited for once in a run, not by every check."""
        with self._deepening:
            if self._undeepened is None:
                self._undeepened = self._fetch_history()
            return self._undeepened

    def _fetch_history(self) -> str:
        if not self.shallow:
            return ""
        done = run_git(self.root, "fetch", "--unshallow", "--quiet", timeout=FETCH_SECONDS)
        if not self.shallow:
            return ""
        return "a shallow clone that could not be deepened: " \
               f"{one_line(last_line(done.stderr) or 'git gave no reason', 300)}"

    # writing

    def rewrite(self, note: Note, new: str) -> bool:
        """Put `new` in place of the note and look at what landed. A file whose
        line ends are mixed is left alone: writing it back would change lines
        nobody asked to change."""
        path = self.root / note.rel
        was = path.read_bytes()
        old = was.decode("utf-8")
        if old.replace("\r\n", "\n") != note.text or (note.crlf and note.text.replace("\n", "\r\n") != old):
            return False
        path.write_bytes((new.replace("\n", "\r\n") if note.crlf else new).encode("utf-8"))
        before, kept = note.text, note.fm
        note.text = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
        note.parse()
        if note.text == new and (note.fm is not None or kept is None):
            return True
        path.write_bytes(was)
        note.text = before
        note.parse()
        return False


def maintain_entries(base: Base) -> list:
    """The maintain entries of the log, oldest first by their own stamps."""
    entries = [entry for entry in re.split(r"^(?=## )", base.text(STATE + "log_maintenance.md"), flags=re.M)
               if entry.startswith("## ") and "| maintain |" in entry.partition("\n")[0]]
    return sorted(entries, key=lambda entry: entry[3:].split("|")[0].strip())


def batches_of(entry: str) -> list:
    """The batches a maintain entry is about."""
    return _BATCH_RE.findall(entry.partition("\n")[0].partition("batch:")[2])


def waiting_batches(base: Base) -> list:
    """Batches of the process log that no maintain entry has integrated, oldest first."""
    made, integrated = set(), set()
    for line in base.text(STATE + "BATCH_LOG.md").splitlines():
        match = _BATCH_RE.fullmatch(table_cells(line)[0].strip("`")) if line.startswith("|") else None
        if match:
            made.add(match.group(0))
    for entry in maintain_entries(base):
        if "Aborted" not in entry.partition("### Errors / Warnings")[2]:
            integrated.update(batches_of(entry))
    return sorted(made - integrated)


def repo_of(folder: Path) -> Path | None:
    done = run_git(folder, "rev-parse", "--show-toplevel")
    return Path(done.stdout.strip()) if done.returncode == 0 and done.stdout.strip() else None


def run_git(cwd: Path, *args: str, timeout: float = 120) -> subprocess.CompletedProcess:
    """git, never asking anything: a prompt in an unattended run is a hang."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    argv = ["git", "-c", "core.quotepath=false", *args]
    try:
        return subprocess.run(argv, cwd=str(cwd), env=env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(argv, 124, "", f"git {args[0]}: no answer in {timeout:.0f} s")
    except OSError as exc:
        return subprocess.CompletedProcess(argv, 127, "", f"git {args[0]}: {exc}")


def one_line(text, limit: int = 160) -> str:
    """Text from a file as it may stand in a report: one line, cut."""
    flat = " ".join(str(text).split())
    return flat if len(flat) <= limit else flat[:limit - 1] + "…"


def last_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def days_ago(today: date, count: int) -> date:
    return today - timedelta(days=count)
