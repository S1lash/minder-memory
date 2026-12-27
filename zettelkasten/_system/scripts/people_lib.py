"""People lifecycle — pure functions shared by the core, backfill and gates.

Deterministic, no I/O beyond reading the name-variant data. Everything that
decides *whether two written names are the same name* lives here, so process,
lint, resolve and the backfill compare names one way.

Name data is layered: `name_variants.template.yaml` is the engine baseline
(`name_variants.yaml` is its byte-identical mirror), `name_variants.local.yaml`
is the owner's additions. With no data at all, names match only by their exact
normalised form — every function below still works.
"""

from __future__ import annotations

import datetime
import functools
import hashlib
import json
import re
import shutil
import tempfile
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from _common import (
    TABLE_PIPE_RE,
    compact_registry_table,
    fenced_lines,
    fold_identity_text,
    identity_slug,
    registry_tables,
    table_cells,
)

SCRIPTS_DIR = Path(__file__).resolve().parent

# Used by auto-create rule R4, the `stt_suspect` flag and linking rule M3.
SURNAME_DISTANCE_MAX = 3

CANDIDATE_SLUG_MAX_LEN = 40
CANDIDATE_HASH_LEN = 8

NEW_RE = re.compile(
    r"^cand-[0-9]{8}-[0-9a-f]{8}-[a-z0-9]+(?:-[a-z0-9]+)*-[1-9][0-9]*$")
LEGACY_RE = re.compile(r"^cand-[0-9]{8}-[a-z0-9]+(?:-[a-z0-9]+)*-[0-9]{2}$")

VARIANTS_BASENAME = "name_variants"
_GROUP_KEY_RE = re.compile(r"^[a-z0-9-]+$")
_CREATED_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_SOFT_FINALS = "аяйь"
_SOURCE_PREFIXES = ("_sources/processed/", "_sources/inbox/")


# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------

norm = fold_identity_text


# ---------------------------------------------------------------------------
# Name-variant data
# ---------------------------------------------------------------------------

@dataclass
class NameVariants:
    groups: dict[str, list[str]] = field(default_factory=dict)
    surname_endings: list[str] = field(default_factory=list)
    inflection_endings: list[str] = field(default_factory=list)
    invalid: list[str] = field(default_factory=list)
    _form_to_key: dict[str, str] = field(default_factory=dict, repr=False)

    @classmethod
    def empty(cls) -> "NameVariants":
        return cls()

    def key_for(self, normalised_form: str) -> str | None:
        return self._form_to_key.get(normalised_form)


def _merge_variant_file(path: Path, into: NameVariants) -> None:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        into.invalid.append(f"{path.name}: unreadable ({exc.__class__.__name__})")
        return
    if data is None:
        return
    if not isinstance(data, dict):
        into.invalid.append(f"{path.name}: top level is not a mapping")
        return

    groups = data.get("groups") or {}
    if not isinstance(groups, dict):
        into.invalid.append(f"{path.name}: groups is not a mapping")
        groups = {}
    for key, forms in groups.items():
        if not isinstance(key, str) or not _GROUP_KEY_RE.match(key):
            into.invalid.append(f"{path.name}: groups.{key!r}: key must match [a-z0-9-]+")
            continue
        if not isinstance(forms, list):
            into.invalid.append(f"{path.name}: groups.{key}: forms are not a list")
            continue
        bucket = into.groups.setdefault(key, [])
        for form in forms:
            if not isinstance(form, str) or not form.strip():
                into.invalid.append(f"{path.name}: groups.{key}: form {form!r} is not text")
                continue
            normalised = norm(form).strip()
            owner_key = into._form_to_key.get(normalised)
            if owner_key is not None and owner_key != key:
                # The first group keeps the form; the duplicate is reported,
                # because a name that resolves to two groups is ambiguous data.
                into.invalid.append(
                    f"{path.name}: groups.{key}: form {normalised!r} already belongs to group {owner_key}")
                continue
            if normalised not in bucket:
                bucket.append(normalised)
            into._form_to_key.setdefault(normalised, key)

    for section, target in (("surname_endings", into.surname_endings),
                            ("inflection_endings", into.inflection_endings)):
        by_language = data.get(section) or {}
        if not isinstance(by_language, dict):
            into.invalid.append(f"{path.name}: {section} is not a mapping")
            continue
        for language, endings in by_language.items():
            if not isinstance(language, str) or not language or not isinstance(endings, list):
                into.invalid.append(f"{path.name}: {section}.{language!r}: not a list")
                continue
            for ending in endings:
                if not isinstance(ending, str) or not ending.strip():
                    into.invalid.append(f"{path.name}: {section}.{language}: ending {ending!r} is not text")
                    continue
                value = norm(ending).strip() if section == "surname_endings" else ending.strip().lower()
                if value not in target:
                    target.append(value)


def load_name_variants(scripts_dir: Path | None = None) -> NameVariants:
    """Engine baseline (template, or its mirror when the template is absent),
    then the owner's local additions. Missing files are not an error."""
    directory = Path(scripts_dir) if scripts_dir is not None else SCRIPTS_DIR
    variants = NameVariants()
    template = directory / f"{VARIANTS_BASENAME}.template.yaml"
    mirror = directory / f"{VARIANTS_BASENAME}.yaml"
    local = directory / f"{VARIANTS_BASENAME}.local.yaml"
    baseline = template if template.exists() else mirror
    for path in (baseline, local):
        if path.exists():
            _merge_variant_file(path, variants)
    variants.surname_endings.sort(key=len, reverse=True)
    return variants


@functools.lru_cache(maxsize=1)
def default_variants() -> NameVariants:
    return load_name_variants(SCRIPTS_DIR)


def _resolve(variants: NameVariants | None) -> NameVariants:
    return variants if variants is not None else default_variants()


# ---------------------------------------------------------------------------
# Keys
# ---------------------------------------------------------------------------

def first_key(token: str, variants: NameVariants | None = None) -> str:
    normalised = norm(token).strip()
    return _resolve(variants).key_for(normalised) or normalised


def surname_stem(surname: str, variants: NameVariants | None = None) -> str:
    """Cut the longest ending that leaves at least three characters; with no
    such ending the normalised surname is its own stem. Endings are tried from
    longest to shortest, so a short surname falls through to a shorter ending
    rather than losing its stem."""
    normalised = norm(surname).strip()
    for ending in _resolve(variants).surname_endings:
        if normalised.endswith(ending) and len(normalised) - len(ending) >= 3:
            return normalised[: -len(ending)]
    return normalised


def person_keys(name: str, variants: NameVariants | None = None) -> tuple[str, str | None]:
    tokens = (name or "").split()
    if not tokens:
        return "", None
    fk = first_key(tokens[0], variants)
    if len(tokens) < 2:
        return fk, None
    return fk, surname_stem(tokens[-1], variants)


# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------

def token_forms(token: str, variants: NameVariants | None = None) -> set[str]:
    base = token[:-1] if token and token[-1].lower() in _SOFT_FINALS else token
    return {token} | {base + ending for ending in _resolve(variants).inflection_endings}


def _form_regex(form: str) -> str:
    return "".join("[её]" if ch.lower() in "её" else re.escape(ch) for ch in form)


def name_pattern(display: str, variants: NameVariants | None = None) -> re.Pattern:
    tokens = (display or "").split()
    if not tokens:
        raise ValueError("name_pattern needs a non-empty display name")
    parts = []
    for token in tokens:
        forms = sorted(token_forms(token, variants), key=lambda f: (-len(f), f))
        parts.append("(?:" + "|".join(_form_regex(f) for f in forms) + ")")
    body = r"\s+".join(parts)
    return re.compile(r"(?<![\w])(" + body + r")(?![\w])", re.IGNORECASE | re.UNICODE)


def same_surname(stem_a: str, stem_b: str) -> bool:
    """Whether two stems are spellings of one surname. The distance allowed grows
    with the length: three letters are a typo in a long surname and another
    person in a short one («Попов» and «Петров»)."""
    limit = min(SURNAME_DISTANCE_MAX, max(len(stem_a), len(stem_b)) // 3)
    return levenshtein(stem_a, stem_b) <= limit


def spells(word: str, surname: str) -> bool:
    """Whether a written word may be `surname` in some spelling or case. Wider
    than `same_surname`: an adjectival surname changes more letters between cases
    («-ский», «-ского») than a typo does, so a long shared beginning is enough."""
    a, b = norm(word).strip(), norm(surname).strip()
    if same_surname(surname_stem(word), surname_stem(surname)):
        return True
    shared = 0
    for x, y in zip(a, b):
        if x != y:
            break
        shared += 1
    return shared >= max(5, min(len(a), len(b)) - 3)


_NEXT_WORD_RE = re.compile(r"[ ]([^\W\d_]+(?:-[^\W\d_]+)*)")


def next_surname(text: str, end: int) -> str | None:
    """The capitalised word right after a name that ends at `end` — the place
    where a surname stands."""
    m = _NEXT_WORD_RE.match(text, end)
    return m.group(1) if m and len(m.group(1)) > 2 and m.group(1).istitle() else None


def names_namesake(word: str, own: list[str], others: list[str]) -> bool:
    """Whether the word after a name says it is another person: the surname of a
    known namesake (`others`) and in no spelling one of `own`."""
    return not any(spells(word, s) for s in own) and any(spells(word, s) for s in others)


def levenshtein(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        current = [i]
        for j, cb in enumerate(b, start=1):
            current.append(min(previous[j] + 1, current[j - 1] + 1,
                               previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


# ---------------------------------------------------------------------------
# Sources and candidate ids
# ---------------------------------------------------------------------------

def normalize_source(source: str | None) -> str | None:
    """`_sources/processed/plaud/2026-05-25T13:34:27Z/transcript.md` →
    `plaud/2026-05-25T13-34-27Z`: the identity of a source, whichever of its
    files a note points at."""
    if source is None:
        return None
    value = source.strip()
    for prefix in _SOURCE_PREFIXES:
        if value.startswith(prefix):
            value = value[len(prefix):]
            break
    segments = value.rstrip("/").split("/")
    if len(segments) > 1 and "." in segments[-1]:
        segments = segments[:-1]
    return "/".join(segments).replace(":", "-")


def candidate_id(record_id: str, created: str, name_display: str, ordinal: int) -> str:
    if not isinstance(record_id, str) or not record_id:
        raise ValueError("record_id must be a non-empty string")
    if not isinstance(created, str) or not _CREATED_RE.match(created):
        raise ValueError(f"created must be YYYY-MM-DD, got {created!r}")
    if not isinstance(name_display, str) or not name_display.strip():
        raise ValueError("name_display must be a non-empty string")
    if isinstance(ordinal, bool) or not isinstance(ordinal, int) or ordinal < 1:
        raise ValueError(f"ordinal must be an integer >= 1, got {ordinal!r}")
    digest = hashlib.sha1(record_id.encode("utf-8")).hexdigest()[:CANDIDATE_HASH_LEN]
    slug = identity_slug(name_display, max_len=CANDIDATE_SLUG_MAX_LEN, fallback=True)
    value = f"cand-{created.replace('-', '')}-{digest}-{slug}-{ordinal}"
    if not NEW_RE.match(value):
        raise ValueError(f"candidate id does not match the grammar: {value}")
    return value


def is_candidate_id(value: object) -> bool:
    return isinstance(value, str) and bool(NEW_RE.match(value) or LEGACY_RE.match(value))


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

class PeopleError(Exception):
    """A refused people operation. `code` is the `E_*` name the CLI reports."""

    def __init__(self, code: str, message: str = "", **details):
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code
        self.details = details


class EditDrift(PeopleError):
    def __init__(self, message: str = "", **details):
        super().__init__("E_EDIT_DRIFT", message, **details)


def _lf(text: str) -> str:
    return text.replace("\r\n", "\n")


def _read_text(path: Path) -> str:
    return _lf(path.read_text(encoding="utf-8"))


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(_lf(text))


# ---------------------------------------------------------------------------
# Markers and forbidden places (§5.3)
# ---------------------------------------------------------------------------

MARKER_RE = re.compile(r"<!--cand:([^\s<>]+?)-->")
_FRONTMATTER_BLOCK_RE = re.compile(r"\A---\n.*?\n---[ \t]*(?:\n|\Z)", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
# A label may be wrapped onto the next line; a blank line or another bracket ends it.
_WIKILINK_RE = re.compile(r"\[\[[^\n]*?\]\]|\[\[(?:[^\[\]\n]|\n(?![ \t]*\n))*\]\]")
_URL_RE = re.compile(r"https?://\S+")
# A block id (`^task-…`) is a whitespace-separated token. A marker inside it or
# right after it is part of the token, so `check` sees the one that got there.
_BLOCK_ID_RE = re.compile(r"(?<!\S)\^[\w-](?:[\w-]|<!--cand:[^\s<>]+?-->)*")
_PID_CHARS = r"[a-z0-9][a-z0-9-]*"
REGISTRY_ID_SHAPE = re.compile(rf"^{_PID_CHARS}$")


def marker(candidate: str) -> str:
    return f"<!--cand:{candidate}-->"


def _fenced_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    offset = 0
    open_at: int | None = None
    lines = text.split("\n")
    for line, fenced in zip(lines, fenced_lines(lines)):
        if fenced and open_at is None:
            open_at = offset
        elif not fenced and open_at is not None:
            spans.append((open_at, offset - 1))
            open_at = None
        offset += len(line) + 1
    if open_at is not None:
        spans.append((open_at, len(text)))
    return spans


def forbidden_spans(text: str) -> list[tuple[int, int]]:
    """Places a marker never goes: frontmatter, fenced and inline code, HTML
    comments other than candidate markers, wikilinks, URLs, block ids."""
    text = _lf(text)
    spans: list[tuple[int, int]] = []
    fm = _FRONTMATTER_BLOCK_RE.match(text)
    if fm:
        spans.append((fm.start(), fm.end()))
    spans.extend(_fenced_spans(text))
    spans.extend((m.start(), m.end()) for m in _INLINE_CODE_RE.finditer(text))
    spans.extend((m.start(), m.end()) for m in _HTML_COMMENT_RE.finditer(text)
                 if not MARKER_RE.fullmatch(m.group(0)))
    spans.extend((m.start(), m.end()) for m in _WIKILINK_RE.finditer(text))
    spans.extend((m.start(), m.end()) for m in _URL_RE.finditer(text))
    spans.extend((m.start(), m.end()) for m in _BLOCK_ID_RE.finditer(text))
    return spans


def _overlaps(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    return any(s < end and start < e for s, e in spans)


def allowed_name_matches(text: str, display: str,
                         variants: NameVariants | None = None) -> list[tuple[int, int]]:
    """Where `display` is written in `text` and a marker may follow it.

    A match the producer wrapped across two lines is not one of them: a marker
    after it closes no form (`check` reports `state-form-mismatch`), and
    attaching would have to put a line break inside a wikilink label — a rewrite
    of the owner's line. Such an occurrence stays surfaced by `people_pending`."""
    text = _lf(text)
    # A marker is a legal place for a marker, never a place where a name is written.
    spans = forbidden_spans(text) + [(m.start(), m.end()) for m in MARKER_RE.finditer(text)]
    pattern = name_pattern(display, variants)
    return [(m.start(1), m.end(1)) for m in pattern.finditer(text)
            if "\n" not in m.group(1)
            and not _overlaps(m.start(1), m.end(1), spans)]


def _open_insert_point(text: str, start: int, end: int) -> int:
    if text[end:end + 2] == "**" and (text[max(0, start - 3):start] == "**@"
                                     or text[max(0, start - 2):start] == "**"):
        return end + 2
    return end


def place_markers(text: str, candidate: str, display: str,
                  offsets: list[int] | None = None,
                  variants: NameVariants | None = None) -> tuple[str, int]:
    """Put `candidate`'s marker after every allowed match of the name (or only
    the matches starting at `offsets`). A match already followed by any
    candidate marker is left alone. Returns the LF text and markers placed."""
    text = _lf(text)
    matches = allowed_name_matches(text, display, variants)
    if offsets is not None:
        starts = {s for s, _ in matches}
        bad = [o for o in offsets if o not in starts]
        if bad:
            raise PeopleError("E_OFFSET_INVALID", f"not the start of an allowed name match: {bad}")
        wanted = set(offsets)
        matches = [m for m in matches if m[0] in wanted]
    placed = 0
    for start, end in sorted(matches, reverse=True):
        point = _open_insert_point(text, start, end)
        if MARKER_RE.match(text, point):
            continue
        text = text[:point] + marker(candidate) + text[point:]
        placed += 1
    return text, placed


@dataclass(frozen=True)
class MarkerForm:
    form: str            # P1 | P2 | P3 | P4 | unknown
    state: str           # open | attached | unknown
    pid: str | None
    span: str | None
    start: int          # start of the whole form
    end: int            # end of the marker
    line_start: int
    line_end: int


_ATTACHED_P3_RE = re.compile(rf"\*\*@({_PID_CHARS})\*\*$")
_ATTACHED_P4_RE = re.compile(rf"\*\*\[\[({_PID_CHARS})\\?\|([^\]\n]+?)\]\]\*\*$")
_ATTACHED_P1_RE = re.compile(rf"\[\[({_PID_CHARS})\\?\|([^\]\n]+?)\]\]$")
_OPEN_P3_RE = re.compile(r"\*\*@([^*\n]+)\*\*$")
_OPEN_P4_RE = re.compile(r"\*\*([^*\n@][^*\n]*)\*\*$")


def marker_forms(text: str, candidate: str, display: str,
                 variants: NameVariants | None = None) -> list[MarkerForm]:
    """Every marker of `candidate`, read as the P1–P4 form it closes."""
    text = _lf(text)
    pattern = name_pattern(display, variants)
    token = marker(candidate)
    out: list[MarkerForm] = []
    search_from = 0
    while True:
        p = text.find(token, search_from)
        if p < 0:
            break
        search_from = p + len(token)
        line_start = text.rfind("\n", 0, p) + 1
        line_end_idx = text.find("\n", p)
        line_end = len(text) if line_end_idx < 0 else line_end_idx
        head = text[line_start:p]
        in_table = text[line_start:line_end].lstrip().startswith("|")
        base = dict(end=p + len(token), line_start=line_start, line_end=line_end)

        m = _ATTACHED_P3_RE.search(head)
        if m:
            out.append(MarkerForm("P3", "attached", m.group(1), None, line_start + m.start(), **base))
            continue
        m = _ATTACHED_P4_RE.search(head)
        if m:
            out.append(MarkerForm("P4", "attached", m.group(1), m.group(2), line_start + m.start(), **base))
            continue
        m = _ATTACHED_P1_RE.search(head)
        if m:
            out.append(MarkerForm("P2" if in_table else "P1", "attached", m.group(1), m.group(2),
                                  line_start + m.start(), **base))
            continue
        m = _OPEN_P3_RE.search(head)
        if m and pattern.fullmatch(m.group(1)):
            out.append(MarkerForm("P3", "open", None, m.group(1), line_start + m.start(), **base))
            continue
        m = _OPEN_P4_RE.search(head)
        if m and pattern.fullmatch(m.group(1)):
            out.append(MarkerForm("P4", "open", None, m.group(1), line_start + m.start(), **base))
            continue
        span_start = None
        for s in range(line_start, p):
            if pattern.fullmatch(text, s, p):
                span_start = s
                break
        if span_start is not None:
            out.append(MarkerForm("P2" if in_table else "P1", "open", None, text[span_start:p],
                                  span_start, **base))
            continue
        out.append(MarkerForm("unknown", "unknown", None, None, p, **base))
    return out


def _in_table(text: str, form: MarkerForm) -> bool:
    return text[form.line_start:form.line_end].lstrip().startswith("|")


def _render_attached(text: str, form: MarkerForm, candidate: str, pid: str) -> str:
    pipe = "\\|" if _in_table(text, form) else "|"
    if form.form == "P3":
        body = f"**@{pid}**"
    elif form.form == "P4":
        body = f"**[[{pid}{pipe}{form.span}]]**"
    else:
        body = f"[[{pid}{pipe}{form.span}]]"
    return body + marker(candidate)


def _render_relinked(text: str, form: MarkerForm, pid: str) -> str:
    """The form of a person recognised exactly: a link and no marker."""
    return MARKER_RE.sub("", _render_attached(text, form, "x", pid))


def _render_released(form: MarkerForm, display: str) -> str:
    label = form.span if form.span is not None else display
    if form.form == "P3":
        return f"**@{label}**"
    if form.form == "P4":
        return f"**{label}**"
    return label


def _body_is_fragment(edit: dict) -> bool:
    """A fragment edit carries the marker on both sides; anything else is a
    whole-line edit. This also reads an inverted line edit correctly, where only
    one side carries the marker."""
    return bool(MARKER_RE.search(edit["before"]) and MARKER_RE.search(edit["after"]))


def apply_body_edit(text: str, edit: dict) -> str:
    """Replace `before` with `after`, exactly `count` times: as substrings for a
    fragment edit, as whole lines otherwise. Forwards only.

    A fenced block is never touched. The engine owns the markup it wrote; inside
    a fence the same characters are a transcript the owner pasted, and rewriting
    them would change their words rather than our markup."""
    text = _lf(text)
    source, target, count = edit["before"], edit["after"], edit["count"]
    lines = text.split("\n")
    open_lines = _unfenced(lines, source)
    if _body_is_fragment(edit):
        found = sum(lines[i].count(source) for i in open_lines)
        if found != count:
            raise EditDrift(f"{edit.get('path')}: expected {count} of {source!r}, found {found}")
        for i in open_lines:
            lines[i] = lines[i].replace(source, target)
        return "\n".join(lines)
    hits = [i for i in open_lines if lines[i] == source]
    if len(hits) != count:
        raise EditDrift(f"{edit.get('path')}: expected {count} line(s) {source!r}, found {len(hits)}")
    for i in hits:
        lines[i] = target
    return "\n".join(lines)


def _unfenced(lines: list[str], source: str) -> list[int]:
    """Indexes of the lines an edit may touch. A source spanning several lines
    is matched over the whole text as before — markers never span a line, so
    this is the inverse of a line edit, not a fenced one."""
    if "\n" in source:
        return list(range(len(lines)))
    fenced = fenced_lines(lines)
    return [i for i in range(len(lines)) if not fenced[i]]


def invert_body_edit(edit: dict) -> dict:
    return dict(edit, before=edit["after"], after=edit["before"])


def _body_count(text: str, edit: dict, side: str) -> int:
    """How many times an edit's side occurs where an edit may act — fenced
    blocks excluded, exactly as `apply_body_edit` counts them."""
    value = edit[side]
    lines = _lf(text).split("\n")
    open_lines = _unfenced(lines, value)
    if _body_is_fragment(edit):
        return sum(lines[i].count(value) for i in open_lines)
    return sum(1 for i in open_lines if lines[i] == value)


def _marker_change(edit: dict) -> tuple[set[str], set[str]]:
    """The markers a `body` edit takes away and the ones it puts in."""
    before, after = set(MARKER_RE.findall(edit["before"])), set(MARKER_RE.findall(edit["after"]))
    return before - after, after - before


def marker_count(text: str, candidate: str) -> int:
    """How many markers of `candidate` stand outside fenced blocks."""
    lines = _lf(text).split("\n")
    return sum(lines[i].count(marker(candidate)) for i in _unfenced(lines, ""))


def _body_applied(text: str, edit: dict) -> bool:
    """Whether a `body` edit's result stands (§5.7).

    An edit that only takes a marker away, or only puts one back, holds a whole
    line, and a line lives on: a neighbour on it is answered, a task is ticked,
    the owner rewrites a sentence. What the core owns there is the marker, so
    when the line is no longer found as written the marker alone decides.

    `marks` stands on the edits of a file where one answer links some places of
    a mention and releases others: there the edits share lines and fragments, so
    each answers for its own `before` and for the number of markers left."""
    if "marks" in edit:
        cid = edit["marks"]["candidate"]
        there = marker_count(text, cid)
        return (_body_count(text, edit, "before") == 0
                and edit["marks"].get("min", 0) <= there <= edit["marks"].get("max", there))
    if _body_count(text, edit, "after") == edit["count"]:
        return True
    gone, put = _marker_change(edit)
    if bool(gone) == bool(put):
        return False
    lines = _lf(text).split("\n")
    here = "\n".join(lines[i] for i in _unfenced(lines, ""))
    if gone:
        return not any(marker(cid) in here for cid in gone)
    return all(here.count(marker(cid)) >= edit["after"].count(marker(cid)) * edit["count"] for cid in put)


_ENGINE_MARKUP_RE = re.compile(
    r"^(?P<box>\s*- \[)[ xX](?=\])"
    r"|\[\[[^\[\]|]+\|(?P<label>[^\[\]]*)\]\](?=" + MARKER_RE.pattern + r")"
    r"|(?P<open>\*\*@)[^*\n]+(?P<close>\*\*)"
    r"|" + MARKER_RE.pattern)


def _plain_line(line: str) -> tuple[str, list[int]]:
    """`line` without what the engine writes and rewrites on it — markers, a
    marked link around a name, an executor's id, a task's tick — and, for every
    character kept, where it ends in `line`."""
    kept: list[tuple[str, int]] = []
    at = 0
    for m in _ENGINE_MARKUP_RE.finditer(line):
        kept += [(line[i], i + 1) for i in range(at, m.start())]
        for group in ("box", "label", "open", "close"):
            if m.group(group) is not None:
                start = m.start(group)
                kept += [(ch, start + n + 1) for n, ch in enumerate(m.group(group))]
        at = m.end()
    kept += [(line[i], i + 1) for i in range(at, len(line))]
    return "".join(ch for ch, _ in kept), [end for _, end in kept]


def _carried_body_edits(text: str, edit: dict) -> list[dict] | None:
    """`edit` — a whole line that gets its marker back — written for the line as
    it stands now, or None when that line is not recognisable. Only what the
    engine itself does to a line may differ; the owner's words may not."""
    def placed(line: str) -> dict[tuple[int, str], re.Match]:
        return {(len(_plain_line(line[:m.end()])[0]), m.group(1)): m for m in MARKER_RE.finditer(line)}

    had, has = placed(edit["before"]), placed(edit["after"])
    if set(had) - set(has) or set(had) == set(has) or "\n" in edit["before"]:
        return None
    wanted, _ = _plain_line(edit["before"])
    marks = [(offset, m) for (offset, cid), m in has.items() if (offset, cid) not in had]
    lines = _lf(text).split("\n")
    found = [lines[i] for i in _unfenced(lines, "") if _plain_line(lines[i])[0] == wanted]
    if len(found) != edit["count"]:
        return None
    out = []
    for line in dict.fromkeys(found):
        ends = _plain_line(line)[1]
        new = line
        for offset, m in reversed(marks):
            name = MARKER_RE.sub("", edit["after"][:m.start()]).split()[-1:]
            if not offset or not name or not line[:ends[offset - 1]].endswith(name[0]):
                return None
            new = new[:ends[offset - 1]] + m.group(0) + new[ends[offset - 1]:]
        carried = dict(edit, before=line, after=new)
        carried["count"] = _body_count(text, carried, "before")
        out.append(carried)
    return out


def plain_offset(text: str, at: int) -> int:
    """Where position `at` of a note's body falls once the engine's own markup is
    taken out. Answers and their undoing change only that markup, so the number
    names one place of the text through all of them."""
    text = _lf(text)
    fm = _FRONTMATTER_BLOCK_RE.match(text)
    start = fm.end() if fm else 0
    line_start = text.rfind("\n", 0, at) + 1
    before = sum(len(_plain_line(line)[0]) + 1 for line in text[start:line_start].split("\n")[:-1])
    line = text[line_start:].split("\n", 1)[0]
    return before + sum(1 for end in _plain_line(line)[1] if line_start + end <= at)


def body_count(text: str, edit: dict) -> int:
    """How many times an edit applies — the one answer, shared by whoever builds
    a `body` edit and by the code that applies it."""
    return _body_count(text, edit, "before")


def marker_edits(text: str, path: str, candidate: str, display: str, to: str,
                 pid: str | None = None,
                 variants: NameVariants | None = None, only=None) -> list[dict]:
    """`body` edits that move `candidate`'s markers in one file to `attached`
    (to `pid`), `released` (markers removed, name left as prose) or `relinked`
    (markers removed, the name a link to `pid`). `only` picks the forms to move.

    Built by §5.6.2: fragments when the result carries the marker, whole lines
    otherwise, one edit per line. The edits are replayed on a copy and must
    reproduce the positional result exactly, or the file is refused."""
    if to not in ("attached", "released", "relinked"):
        raise ValueError(f"unknown target state {to!r}")
    if to != "released" and not pid:
        raise ValueError(f"{to} needs a pid")
    text = _lf(text)
    forms = [f for f in marker_forms(text, candidate, display, variants) if only is None or only(f)]
    replacements: list[tuple[MarkerForm, str]] = []
    for form in forms:
        if form.form == "unknown":
            raise PeopleError("E_SURFACE_UNRECOGNISED",
                              f"{path}: marker of {candidate} closes no known form")
        if to == "attached":
            if form.state == "attached":
                if form.pid != pid:
                    raise EditDrift(f"{path}: {candidate} is linked to {form.pid}")
                continue
            replacements.append((form, _render_attached(text, form, candidate, pid)))
        elif to == "relinked":
            replacements.append((form, _render_relinked(text, form, pid)))
        else:
            replacements.append((form, _render_released(form, display)))
    if not replacements:
        return []

    expected = text
    for form, new in sorted(replacements, key=lambda r: r[0].start, reverse=True):
        expected = expected[:form.start] + new + expected[form.end:]

    edits: list[dict] = []
    if to == "attached":
        groups: dict[str, str] = {}
        order: list[str] = []
        collision = False
        for form, new in replacements:
            old = text[form.start:form.end]
            if old in groups and groups[old] != new:
                collision = True
            if old not in groups:
                groups[old] = new
                order.append(old)
        if not collision:
            edits = [{"kind": "body", "path": path, "before": old, "after": groups[old],
                      "count": 0} for old in order]
            for edit in edits:
                edit["count"] = _body_count(text, edit, "before")
    if not edits:
        by_line: dict[int, list[tuple[MarkerForm, str]]] = {}
        for form, new in replacements:
            by_line.setdefault(form.line_start, []).append((form, new))
        seen: dict[tuple[str, str], dict] = {}
        for line_start in sorted(by_line):
            items = by_line[line_start]
            line_end = items[0][0].line_end
            line = text[line_start:line_end]
            new_line = line
            for form, new in sorted(items, key=lambda r: r[0].start, reverse=True):
                a, b = form.start - line_start, form.end - line_start
                new_line = new_line[:a] + new + new_line[b:]
            key = (line, new_line)
            if key not in seen:
                seen[key] = {"kind": "body", "path": path, "before": line, "after": new_line, "count": 0}
                edits.append(seen[key])
        for edit in edits:
            edit["count"] = _body_count(text, edit, "before")

    replay = text
    try:
        for edit in edits:
            replay = apply_body_edit(replay, edit)
    except EditDrift as exc:
        raise PeopleError("E_EDIT_AMBIGUOUS", f"{path}: {exc}") from exc
    if replay != expected:
        raise PeopleError("E_EDIT_AMBIGUOUS", f"{path}: edits for {candidate} do not replay exactly")
    return edits


def p5_line(note_id: str, title: str, date: str, candidate: str | None = None) -> str:
    line = f"- [[{note_id}|{title}]] — {date}"
    return line + marker(candidate) if candidate else line


# ---------------------------------------------------------------------------
# Frontmatter lists — line editor that keeps each list's written form
# ---------------------------------------------------------------------------

_BLOCK_ITEM_RE = re.compile(r"^(\s*)-\s+(.*?)\s*$")
_DEFAULT_ITEM_INDENT = "  "


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _split_frontmatter(text: str) -> tuple[list[str], list[str]] | None:
    lines = _lf(text).split("\n")
    if not lines or lines[0].rstrip() != "---":
        return None
    for j in range(1, len(lines)):
        if lines[j].rstrip() == "---":
            return lines[: j + 1], lines[j + 1:]
    return None


@dataclass
class _ListField:
    key_index: int
    style: str                 # block | flow | empty
    items: list[str]           # unquoted values
    raw_items: list[str]       # as written
    item_indexes: list[int]    # block item line indexes
    indent: str


def _find_list(fm: list[str], field_name: str) -> _ListField | None:
    key_re = re.compile(rf"^{re.escape(field_name)}:(.*)$")
    for i in range(1, len(fm) - 1):
        m = key_re.match(fm[i])
        if not m:
            continue
        rest = m.group(1).strip()
        if rest == "":
            idx, raw, indent = [], [], None
            k = i + 1
            while k < len(fm) - 1:
                im = _BLOCK_ITEM_RE.match(fm[k])
                if not im:
                    break
                indent = im.group(1) if indent is None else indent
                idx.append(k)
                raw.append(im.group(2))
                k += 1
            style = "block" if idx else "empty"
            return _ListField(i, style, [_unquote(r) for r in raw], raw, idx, indent or "")
        if rest.startswith("[") and rest.endswith("]"):
            inner = rest[1:-1].strip()
            raw = [r.strip() for r in inner.split(",")] if inner else []
            return _ListField(i, "flow", [_unquote(r) for r in raw], raw, [], "")
        raise PeopleError("E_FM_NOT_LIST", f"frontmatter field {field_name} is not a list")
    return None


def yaml_scalar(value: str, flow: bool = False) -> str:
    """`value` as YAML writes it: plain where plain is safe, quoted otherwise.
    `flow=True` quotes for a `[a, b]` list, where a comma also needs quotes."""
    if flow:
        return yaml.safe_dump([value], allow_unicode=True, default_flow_style=True,
                              width=10 ** 9).strip()[1:-1]
    text = yaml.safe_dump(value, allow_unicode=True, width=10 ** 9)
    if text.endswith("\n...\n"):
        text = text[: -len("\n...\n")]
    return text.rstrip("\n")


def _file_item_indent(fm: list[str]) -> str:
    for line in fm[1:-1]:
        m = _BLOCK_ITEM_RE.match(line)
        if m:
            return m.group(1)
    return _DEFAULT_ITEM_INDENT


def fm_items(text: str, field_name: str) -> list[str] | None:
    split = _split_frontmatter(text)
    if split is None:
        return None
    found = _find_list(split[0], field_name)
    return None if found is None else list(found.items)


def _field_end(fm: list[str], found: _ListField) -> int:
    return found.item_indexes[-1] + 1 if found.item_indexes else found.key_index + 1


def fm_add(text: str, field_name: str, item: str) -> str:
    split = _split_frontmatter(text)
    if split is None:
        raise PeopleError("E_FM_MISSING", "file has no frontmatter")
    fm, body = split
    found = _find_list(fm, field_name)
    if found is not None and item in found.items:
        return "\n".join(fm + body)
    if found is None:
        indent = _file_item_indent(fm)
        insert_at = _insert_position(fm, field_name)
        fm[insert_at:insert_at] = [f"{field_name}:", f"{indent}- {yaml_scalar(item)}"]
    elif found.style == "block":
        fm.insert(_field_end(fm, found), f"{found.indent}- {yaml_scalar(item)}")
    elif found.style == "flow" and found.raw_items:
        fm[found.key_index] = f"{field_name}: [{', '.join(found.raw_items + [yaml_scalar(item, flow=True)])}]"
    else:
        indent = _file_item_indent(fm)
        fm[found.key_index] = f"{field_name}:"
        fm.insert(found.key_index + 1, f"{indent}- {yaml_scalar(item)}")
    return "\n".join(fm + body)


def fm_remove(text: str, field_name: str, item: str) -> str:
    split = _split_frontmatter(text)
    if split is None:
        raise PeopleError("E_FM_MISSING", "file has no frontmatter")
    fm, body = split
    found = _find_list(fm, field_name)
    if found is None or item not in found.items:
        return "\n".join(fm + body)
    remaining_raw = [r for r, v in zip(found.raw_items, found.items) if v != item]
    if found.style == "block":
        for k in reversed([k for k, v in zip(found.item_indexes, found.items) if v == item]):
            del fm[k]
        if not remaining_raw:
            if field_name == "people_pending":
                del fm[found.key_index]
            else:
                fm[found.key_index] = f"{field_name}: []"
    else:
        if not remaining_raw and field_name == "people_pending":
            del fm[found.key_index]
        else:
            fm[found.key_index] = f"{field_name}: [{', '.join(remaining_raw)}]"
    return "\n".join(fm + body)


def _insert_position(fm: list[str], field_name: str) -> int:
    """Where an absent field goes: `people_pending` straight after `people:`,
    without it straight after `kind:` (§5.4); otherwise, and for every other
    field, last in the frontmatter."""
    if field_name == "people_pending":
        people = _find_list(fm, "people")
        if people is not None:
            return _field_end(fm, people)
        for i in range(1, len(fm) - 1):
            if re.match(r"^kind:", fm[i]):
                return i + 1
    return len(fm) - 1


def _field_bounds(fm: list[str], field_name: str) -> tuple[int, int] | None:
    key_re = re.compile(rf"^{re.escape(field_name)}:(.*)$")
    for i in range(1, len(fm) - 1):
        m = key_re.match(fm[i])
        if not m:
            continue
        end = i + 1
        if m.group(1).strip() == "":
            while end < len(fm) - 1 and _BLOCK_ITEM_RE.match(fm[end]):
                end += 1
        return i, end
    return None


def fm_field_lines(text: str, field_name: str) -> list[str]:
    """The exact frontmatter lines of `field_name` (its key line and block
    items), or [] when the field is absent."""
    split = _split_frontmatter(text)
    if split is None:
        return []
    bounds = _field_bounds(split[0], field_name)
    return [] if bounds is None else split[0][bounds[0]:bounds[1]]


def fm_replace_field(text: str, field_name: str, lines: list[str]) -> str:
    """`text` with the field's lines replaced by `lines` verbatim. An absent
    field is inserted where `fm_add` puts it; empty `lines` remove the field."""
    split = _split_frontmatter(text)
    if split is None:
        raise PeopleError("E_FM_MISSING", "file has no frontmatter")
    fm, body = split
    bounds = _field_bounds(fm, field_name)
    if bounds is None:
        at = _insert_position(fm, field_name)
        fm[at:at] = list(lines)
    else:
        fm[bounds[0]:bounds[1]] = list(lines)
    return "\n".join(fm + body)


_FM_SCALAR_RE = r"^{key}:\s*(.+?)\s*$"


def fm_scalar(text: str, key: str) -> str | None:
    """A scalar frontmatter value, surrounding quotes removed."""
    split = _split_frontmatter(text)
    if split is None:
        return None
    pattern = re.compile(_FM_SCALAR_RE.format(key=re.escape(key)))
    for line in split[0][1:-1]:
        m = pattern.match(line)
        if m:
            value = m.group(1)
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            return value
    return None


def body_text(text: str) -> str:
    split = _split_frontmatter(text)
    return "\n".join(split[1]) if split else _lf(text)


def _still_held(rel: str, text: str, pid: str, attached: dict[str, set[str]]) -> bool:
    """Whether something besides the reversed decision keeps `pid` in the
    `people:`/`tags:` of the note `rel` (§5.6.1): another candidate linked to the
    person that names this note among its files, with or without a marker in the
    text, or a link in the text without a marker or with such a candidate's.
    `attached` maps those candidates to their files."""
    if any(rel in files for files in attached.values()):
        return True
    body = body_text(text)
    ref = re.compile(
        rf"(\*\*@{re.escape(pid)}\*\*|\[\[{re.escape(pid)}(?:\]\]|\\?\|[^\]\n]*\]\]))(\*\*)?")
    for m in ref.finditer(body):
        following = MARKER_RE.match(body, m.end())
        if following is None or following.group(1) in attached:
            return True
    return False


# ---------------------------------------------------------------------------
# JSONL journals
# ---------------------------------------------------------------------------

def read_jsonl(path: Path) -> list[dict]:
    """Rows of a journal, identical lines once, in file order. A line that is
    not a JSON object is skipped."""
    path = Path(path)
    if not path.exists():
        return []
    seen: set[str] = set()
    rows: list[dict] = []
    for raw in _lf(path.read_bytes().decode("utf-8")).split("\n"):
        line = raw.strip()
        if not line or line in seen:
            continue
        seen.add(line)
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            rows.append(obj)
    return rows


def append_jsonl(path: Path, obj: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(obj, ensure_ascii=False) + "\n"
    lead = b""
    if path.exists() and path.stat().st_size:
        with path.open("rb") as fh:
            fh.seek(-1, 2)
            if fh.read(1) != b"\n":
                lead = b"\n"
    with path.open("ab") as fh:
        fh.write(lead + line.encode("utf-8"))


def journal_lines(path: Path) -> int:
    """Physical lines of a journal file; the next appended line takes this
    number plus one."""
    path = Path(path)
    if not path.exists():
        return 0
    data = path.read_bytes()
    return data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)


# ---------------------------------------------------------------------------
# Schemas (§5.5, §5.6)
# ---------------------------------------------------------------------------

_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_TS_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
_TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
_SHA1_RE = re.compile(r"^[0-9a-f]{40}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

OCCURRENCE_FIELDS = (
    "schema", "candidate_id", "record_id", "record_date", "source", "files",
    "name_written", "name_display", "surname_display", "quote", "quote_origin",
    "role_hint", "org_hint", "domain", "related_people", "suggested_ids",
    "proposed_id", "proposal_evidence", "exclude_ids", "flags", "captured_at",
    "captured_by", "legacy_sha1",
)
FLAG_NAMES = ("namesake_suspect", "stt_suspect", "external_party", "not_person_suspect")
QUOTE_ORIGINS = ("transcript", "summary", "note", "none")
CAPTURED_BY = ("process", "backfill", "bootstrap")
# Occurrences with no record behind them: history, and the owner's own table.
RECORDLESS_CAPTURE = ("backfill", "bootstrap")

DECISION_FIELDS = (
    "schema", "decision_id", "ts", "candidate_id", "action", "target", "basis", "by",
    "policy", "reason", "name_full_key", "role_conflict", "evidence", "edits",
    "reverses", "gate",
)
ACTIONS = ("link", "unlink", "propose", "judge", "attach", "create", "dismiss", "detach", "forget",
           "correct")
TERMINAL_ACTIONS = ("attach", "create", "dismiss", "forget")
BASES = ("exact", "alias", "context", "rule", "owner", "repeat", "legacy")
DECIDED_BY = ("process", "lint", "resolve", "person-add", "backfill")
POLICIES = ("auto", "journal")
DISMISS_REASONS = ("one_off", "not_person")
VERDICTS = ("same", "different", "unknown")  # M1

EDIT_FIELDS = {
    "body": ("path", "before", "after", "count"),
    "line-insert": ("path", "section", "line"),
    "line-delete": ("path", "section", "line"),
    "fm-add": ("path", "field", "item"),
    "fm-remove": ("path", "field", "item"),
    "row-insert": ("section", "id", "cells"),
    "row-delete": ("section", "id", "cells"),
    "row-move": ("id", "from_section", "from_cells", "to_section", "to_cells"),
    "profile-create": ("path", "sha256", "content"),
    "profile-delete": ("path", "sha256", "git_ref"),
}


def _is_str_list(value) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _opt_str(value) -> bool:
    return value is None or isinstance(value, str)


PROFILE_PEOPLE_HEADING = "people who matter"
PROFILE_SOURCE = "describe-me"


def profile_occurrences(text: str, date: str, existing: list[dict]) -> list[dict]:
    """Occurrences for the rows of the owner's «People who matter» table
    (describe-me profile), written by `/minder:mem:bootstrap`.

    A row still carrying the template's `{…}` placeholders is skipped, and so is
    a row an earlier bootstrap already captured (same quote), so a re-run on any
    day adds nothing. `Relationship` joins `Role` in `role_hint`; the canonical
    id column is not carried — a person's id is decided at `create`."""
    lines = text.split("\n")
    captured = {o.get("quote") for o in existing if o.get("captured_by") == "bootstrap"}
    taken = {o.get("candidate_id") for o in existing}
    out: list[dict] = []
    for table in registry_tables(lines):
        heading = (table.heading or "").lstrip("#").strip().lower()
        if not heading.startswith(PROFILE_PEOPLE_HEADING) or table.headers is None:
            continue
        columns = [h.strip().lower() for h in table.headers]

        def column(prefix: str) -> int | None:
            return next((k for k, h in enumerate(columns) if h.startswith(prefix)), None)

        at = {key: column(key) for key in ("name", "role", "org", "relationship")}
        if at["name"] is None:
            continue
        for index in table.row_indexes:
            row = lines[index].strip()
            cells = table_cells(lines[index])
            value = {key: (cells[k].strip() if k is not None and k < len(cells) else "")
                     for key, k in at.items()}
            name = value["name"]
            if not name or "{" in row or row in captured:
                continue
            role_hint = ", ".join(v for v in (value["role"], value["relationship"]) if v) or None
            ordinal = 1
            cid = candidate_id(PROFILE_SOURCE, date, name, ordinal)
            while cid in taken:
                ordinal += 1
                cid = candidate_id(PROFILE_SOURCE, date, name, ordinal)
            taken.add(cid)
            tokens = name.split()
            out.append({
                "schema": 2, "candidate_id": cid, "record_id": None, "record_date": date,
                "source": PROFILE_SOURCE, "files": [], "name_written": name, "name_display": name,
                # The surname is the LAST token: in a full Russian name the second one is
                # the patronymic, and two people who share a first name and a patronymic
                # are not one person — `occurrence_name` reads the surname the same way.
                "surname_display": tokens[-1] if len(tokens) >= 2 else None,
                "quote": row, "quote_origin": "note", "role_hint": role_hint,
                "org_hint": value["org"] or None, "domain": "work" if value["org"] else "personal",
                "related_people": [], "suggested_ids": [], "proposed_id": None,
                "proposal_evidence": None, "exclude_ids": [],
                "flags": {flag: False for flag in FLAG_NAMES},
                "captured_by": "bootstrap", "legacy_sha1": None,
            })
    return out


def validate_occurrence(obj: dict) -> list[str]:
    """Structural check of one `schema: 2` occurrence line; [] when valid."""
    if not isinstance(obj, dict):
        return ["occurrence is not an object"]
    errors = [f"missing field {f}" for f in OCCURRENCE_FIELDS if f not in obj]
    if errors:
        return errors
    recordless = obj["captured_by"] in RECORDLESS_CAPTURE
    if obj["schema"] != 2:
        errors.append("schema must be 2")
    if not is_candidate_id(obj["candidate_id"]):
        errors.append("candidate_id does not match the grammar")
    if obj["record_id"] is None:
        if not recordless:
            errors.append("record_id may be null only for occurrences captured by backfill or bootstrap")
    elif not isinstance(obj["record_id"], str) or not obj["record_id"]:
        errors.append("record_id must be a non-empty string or null")
    if not isinstance(obj["record_date"], str) or not _DATE_RE.match(obj["record_date"]):
        errors.append("record_date must be YYYY-MM-DD")
    if not _opt_str(obj["source"]):
        errors.append("source must be a string or null")
    if not _is_str_list(obj["files"]):
        errors.append("files must be a list of strings")
    elif not obj["files"] and not recordless:
        errors.append("files may be empty only for occurrences captured by backfill or bootstrap")
    elif any("\\" in f for f in obj["files"]):
        errors.append("files use / as the path separator")
    for name in ("name_written", "name_display"):
        if not isinstance(obj[name], str) or not obj[name].strip():
            errors.append(f"{name} must be a non-empty string")
    if not _opt_str(obj["surname_display"]):
        errors.append("surname_display must be a string or null")
    if obj["quote_origin"] not in QUOTE_ORIGINS:
        errors.append(f"quote_origin must be one of {QUOTE_ORIGINS}")
    if not isinstance(obj["quote"], str):
        errors.append("quote must be a string")
    elif (obj["quote"] == "") != (obj["quote_origin"] == "none"):
        errors.append("quote is empty exactly when quote_origin is none")
    for name in ("role_hint", "org_hint", "proposed_id", "proposal_evidence"):
        if not _opt_str(obj[name]):
            errors.append(f"{name} must be a string or null")
    if obj["domain"] not in ("work", "personal", None):
        errors.append("domain must be work, personal or null")
    for name in ("related_people", "suggested_ids", "exclude_ids"):
        if not _is_str_list(obj[name]):
            errors.append(f"{name} must be a list of strings")
    if obj["proposed_id"] and not (isinstance(obj["proposal_evidence"], str)
                                   and obj["proposal_evidence"].strip()):
        errors.append("proposal_evidence is required with proposed_id")
    flags = obj["flags"]
    if not (isinstance(flags, dict) and set(flags) == set(FLAG_NAMES)
            and all(isinstance(v, bool) for v in flags.values())):
        errors.append(f"flags must be an object of booleans {FLAG_NAMES}")
    if not isinstance(obj["captured_at"], str) or not _TS_RE.match(obj["captured_at"]):
        errors.append("captured_at must be YYYY-MM-DDTHH:MM:SSZ")
    if obj["captured_by"] not in CAPTURED_BY:
        errors.append(f"captured_by must be one of {CAPTURED_BY}")
    if obj["legacy_sha1"] is not None and not (isinstance(obj["legacy_sha1"], str)
                                               and _SHA1_RE.match(obj["legacy_sha1"])):
        errors.append("legacy_sha1 must be a sha1 hex digest or null")
    return errors


def decision_id(candidate: str | None, action: str, target: str | None, ts: str,
                line: int) -> str:
    """`line` is the 1-based journal line the decision occupies."""
    digest = hashlib.sha1(
        f"{candidate or ''}\n{action}\n{target or ''}\n{ts}\n{line}".encode("utf-8")).hexdigest()[:8]
    return f"dec-{ts.replace('-', '').replace(':', '')}-{digest}"


def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime(_TS_FORMAT)


def next_ts(rows: list[dict], now: str | None = None) -> str:
    """The `ts` of the next journal line: the current time, but at least one
    second after the last line, so one clone's decisions strictly increase (§5.7)."""
    now = now or utc_now()
    last = next((r["ts"] for r in reversed(rows)
                 if isinstance(r.get("ts"), str) and _TS_RE.match(r["ts"])), None)
    if last is None:
        return now
    bumped = (datetime.datetime.strptime(last, _TS_FORMAT)
              + datetime.timedelta(seconds=1)).strftime(_TS_FORMAT)
    return max(now, bumped)


def validate_edit(edit) -> list[str]:
    if not isinstance(edit, dict) or edit.get("kind") not in EDIT_FIELDS:
        return [f"unknown edit kind {edit.get('kind') if isinstance(edit, dict) else edit!r}"]
    kind = edit["kind"]
    errors = [f"{kind}: missing {f}" for f in EDIT_FIELDS[kind] if f not in edit]
    if errors:
        return errors
    if kind == "body" and (isinstance(edit["count"], bool) or not isinstance(edit["count"], int)
                           or edit["count"] < 1):
        errors.append("body: count must be an integer >= 1")
    if kind == "body" and "marks" in edit and not (
            isinstance(edit["marks"], dict) and is_candidate_id(edit["marks"].get("candidate"))
            and all(type(edit["marks"].get(k, 0)) is int for k in ("min", "max"))):
        errors.append("body: marks names a candidate and the least or most markers left")
    if kind in ("row-insert", "row-delete") and not isinstance(edit["cells"], dict):
        errors.append(f"{kind}: cells must be an object")
    if kind == "row-move" and not (isinstance(edit["from_cells"], dict)
                                   and isinstance(edit["to_cells"], dict)):
        errors.append("row-move: cells must be objects")
    if kind in ("profile-create", "profile-delete") and not _SHA256_RE.match(str(edit["sha256"])):
        errors.append(f"{kind}: sha256 must be a hex digest")
    return errors


def validate_decision(obj: dict, line: int | None = None) -> list[str]:
    """Structural check of one `schema: 1` decision line; [] when valid. With
    `line`, the id is also checked against the journal line it occupies."""
    if not isinstance(obj, dict):
        return ["decision is not an object"]
    errors = [f"missing field {f}" for f in DECISION_FIELDS if f not in obj]
    if errors:
        return errors
    action, target, cid = obj["action"], obj["target"], obj["candidate_id"]
    if obj["schema"] != 1:
        errors.append("schema must be 1")
    if action not in ACTIONS:
        errors.append(f"action must be one of {ACTIONS}")
    if obj["basis"] not in BASES:
        errors.append(f"basis must be one of {BASES}")
    if obj["by"] not in DECIDED_BY:
        errors.append(f"by must be one of {DECIDED_BY}")
    if obj["policy"] not in POLICIES + (None,):
        errors.append("policy must be auto, journal or null")
    if not isinstance(obj["ts"], str) or not _TS_RE.match(obj["ts"]):
        errors.append("ts must be YYYY-MM-DDTHH:MM:SSZ")
    elif line is not None and obj["decision_id"] != decision_id(cid, action, target, obj["ts"], line):
        errors.append("decision_id does not match its formula")
    if cid is None:
        if not ((action == "create" and obj["basis"] == "legacy") or action == "forget"):
            errors.append("candidate_id may be null only for create basis legacy and forget")
    elif not is_candidate_id(cid):
        errors.append("candidate_id does not match the grammar")
    if action == "dismiss":
        if target is not None:
            errors.append("dismiss has no target")
        if obj["reason"] not in DISMISS_REASONS:
            errors.append(f"dismiss reason must be one of {DISMISS_REASONS}")
    elif action == "judge":
        if obj["reason"] not in VERDICTS:
            errors.append(f"judge reason must be one of {VERDICTS}")
        if not _SHA1_RE.match(str(obj.get("seen"))):
            errors.append("judge carries the sha1 of what was judged in `seen`")
    elif obj["reason"] is not None:
        errors.append("reason is set only on dismiss and judge")
    if action in ("link", "unlink") and not is_candidate_id(target):
        errors.append(f"{action} target must be a candidate id")
    if action in ("propose", "judge", "attach", "create", "forget") and not (isinstance(target, str) and target):
        errors.append(f"{action} target must be a person id")
    if action == "correct" and target is not None:
        errors.append("correct has no target")
    if action == "detach" and not _opt_str(target):
        errors.append("detach target must be a person id or null")
    for name in ("name_full_key", "evidence", "reverses"):
        if not _opt_str(obj[name]):
            errors.append(f"{name} must be a string or null")
    if obj["role_conflict"] not in (True, False, None):
        errors.append("role_conflict must be a boolean or null")
    if obj["gate"] is not None and not isinstance(obj["gate"], dict):
        errors.append("gate must be an object or null")
    if "dropped" in obj and not (action in ("attach", "create", "detach", "correct")
                                 and _is_str_list(obj["dropped"])):
        errors.append("dropped is a list of files on attach, create, detach or correct")
    if not isinstance(obj["edits"], list):
        errors.append("edits must be a list")
    else:
        for edit in obj["edits"]:
            errors.extend(validate_edit(edit))
    return errors


# ---------------------------------------------------------------------------
# Fold (§5.7, §6)
# ---------------------------------------------------------------------------

@dataclass
class CandidateState:
    candidate_id: str
    state: str = "OPEN"
    pid: str | None = None
    reason: str | None = None
    proposal: str | None = None
    proposal_basis: str | None = None   # `context` — M1 said `same`; `legacy` — nobody judged it
    proposal_evidence: str | None = None
    terminal: dict | None = None
    judged: dict[str, dict] = field(default_factory=dict)  # the last `judge` per person
    undone: list[dict] = field(default_factory=list)  # decisions a `detach` took back
    corrected: set[str] = field(default_factory=set)  # files where every mention proved another person's


@dataclass
class Fold:
    states: dict[str, CandidateState]
    conflicts: list[str]
    created_ids: set[str]
    decisions: list[dict]
    first_captured: dict[str, str]
    _parent: dict[str, str] = field(default_factory=dict, repr=False)

    def _root(self, cid: str) -> str:
        while self._parent.get(cid, cid) != cid:
            cid = self._parent[cid]
        return cid

    def cluster_of(self, cid: str) -> frozenset:
        root = self._root(cid)
        members = {c for c in set(self.states) | set(self._parent) if self._root(c) == root}
        return frozenset(members | {cid})

    def clusters(self) -> list[frozenset]:
        seen: set[str] = set()
        out: list[frozenset] = []
        for cid in sorted(self.states):
            if cid in seen:
                continue
            group = self.cluster_of(cid)
            seen |= group
            out.append(group)
        return out

    def anchor(self, cid: str) -> str:
        return min(self.cluster_of(cid),
                   key=lambda c: (self.first_captured.get(c, "9999-99-99T99:99:99Z"), c))


def _canonical(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def live_links(decisions: list[dict], members=None) -> list[dict]:
    """`link` decisions no later `unlink` cancels (§5.7) — the one reading of
    links for clusters, R6 and M3. With `members`, only links with either end
    among them."""
    links: dict[str, dict] = {}
    for d in sorted(decisions, key=lambda x: x.get("ts", "")):
        action, cid, target = d.get("action"), d.get("candidate_id"), d.get("target")
        if not (cid and target):
            continue
        if action == "link":
            links[d["decision_id"]] = d
        elif action == "unlink":
            if d.get("reverses"):
                links.pop(d["reverses"], None)
                continue
            for key, link in list(links.items()):
                if {link["candidate_id"], link["target"]} == {cid, target}:
                    links.pop(key)
    out = list(links.values())
    if members is not None:
        wanted = set(members)
        out = [link for link in out if link["candidate_id"] in wanted or link["target"] in wanted]
    return out


def parted_pairs(decisions: list[dict]) -> dict[frozenset, dict]:
    """Candidates an `unlink` told apart and nothing joined since: `{pair: unlink}`.

    A link names one pair of a cluster, so undoing it parts more than the pair
    it names — everyone left on one side from everyone left on the other."""
    links: dict[str, frozenset] = {}
    parted: dict[frozenset, dict] = {}

    def side(cid: str) -> set[str]:
        seen, queue = {cid}, [cid]
        while queue:
            at = queue.pop()
            for pair in links.values():
                if at in pair:
                    for other in pair - seen:
                        seen.add(other)
                        queue.append(other)
        return seen

    for d in sorted(decisions, key=lambda x: x.get("ts", "")):
        action, cid, target = d.get("action"), d.get("candidate_id"), d.get("target")
        if action not in ("link", "unlink") or not (cid and target):
            continue
        pair = frozenset((cid, target))
        if action == "link":
            for x in side(cid):
                for y in side(target):
                    parted.pop(frozenset((x, y)), None)
            links[d["decision_id"]] = pair
            continue
        if d.get("reverses"):
            links.pop(d["reverses"], None)
        else:
            links = {key: other for key, other in links.items() if other != pair}
        one = side(cid)
        if target not in one:
            for x in one:
                for y in side(target):
                    parted[frozenset((x, y))] = d
    return parted


def _same_person(a: str | None, b: str | None, resolve_pid) -> bool:
    if a == b:
        return True
    if resolve_pid is None or a is None or b is None:
        return False
    try:
        return resolve_pid(a) == resolve_pid(b)
    except PeopleError:
        return False


def taken_back(state: CandidateState, pid: str | None, resolve_pid) -> bool:
    """Whether the owner has already undone this answer for this mention (§6):
    `pid` as its person, or — with None — closing it. A run never gives such an
    answer again; the owner may. The id is read through later merges, and a part
    of a split person is that person."""
    for d in state.undone:
        target = d.get("target")
        if _same_person(target, pid, resolve_pid):
            return True
        if target is None or pid is None:
            continue
        try:
            resolve_pid(target)
        except PeopleError as exc:
            if pid in exc.details.get("successors", ()):
                return True
    return False


def fold(occurrences: list[dict], decisions: list[dict], resolve_pid=None) -> Fold:
    """Candidate states (§6). `resolve_pid` moves person ids to their live
    successor, so a `forget` after an `attach` of the same person under an
    older id is the T15 pair rather than a conflict (§5.7)."""
    first_captured: dict[str, str] = {}
    proposals: dict[str, tuple[str, str, str | None]] = {}
    for occ in occurrences:
        if occ.get("schema") != 2:
            continue
        cid, at = occ["candidate_id"], occ.get("captured_at") or ""
        if cid not in first_captured or at < first_captured[cid]:
            first_captured[cid] = at
        if occ.get("proposed_id") and (cid not in proposals or at < proposals[cid][0]):
            proposals[cid] = (at, occ["proposed_id"], occ.get("proposal_evidence"))
    states = {cid: CandidateState(cid) for cid in first_captured}
    for cid, (_, pid, evidence) in proposals.items():
        st = states[cid]
        st.proposal, st.proposal_basis, st.proposal_evidence = pid, "context", evidence

    unique: dict[str, dict] = {}
    for d in decisions:
        unique.setdefault(_canonical(d), d)
    ordered = sorted(unique.values(), key=lambda d: d.get("ts", ""))  # stable: file order on equal ts

    conflicts: set[str] = set()
    created: set[str] = set()
    for d in ordered:
        action, cid, target = d.get("action"), d.get("candidate_id"), d.get("target")
        if action == "create" and target:
            created.add(target)
        if cid is None:
            continue
        st = states.setdefault(cid, CandidateState(cid))
        if action == "propose":
            st.proposal, st.proposal_basis, st.proposal_evidence = target, d.get("basis"), d.get("evidence")
        elif action == "judge":
            st.judged[target] = d
            if d.get("reason") == "same":
                st.proposal, st.proposal_basis, st.proposal_evidence = target, "context", d.get("evidence")
            elif (d.get("reason") == "different" and st.proposal is not None
                    and _same_person(st.proposal, target, resolve_pid)):
                st.proposal = st.proposal_basis = st.proposal_evidence = None
        elif action in TERMINAL_ACTIONS:
            prev = st.terminal
            if prev is not None:
                legal = ((action == "forget" and prev["action"] in ("attach", "create")
                          and _same_person(prev.get("target"), target, resolve_pid))
                         or (action == prev["action"] and target == prev.get("target")
                             and d.get("reason") == prev.get("reason")))
                if not legal:
                    conflicts.add(cid)
            if action in ("attach", "create"):
                st.state, st.pid, st.reason = "ATTACHED", target, None
            elif action == "dismiss":
                st.state, st.pid, st.reason = "DISMISSED", None, d.get("reason")
            else:
                st.state, st.pid, st.reason = "FORGOTTEN", target, None
            st.terminal = d
        elif action == "correct":
            st.corrected.update(d.get("dropped") or [])
        elif action == "detach":
            st.undone.append(st.terminal or d)
            st.corrected.update(d.get("dropped") or [])
            st.state, st.pid, st.reason, st.terminal = "OPEN", None, None, None
            if st.proposal is not None and _same_person(st.proposal, target, resolve_pid):
                st.proposal = st.proposal_basis = st.proposal_evidence = None

    parent: dict[str, str] = {}

    def root(c: str) -> str:
        while parent.get(c, c) != c:
            c = parent[c]
        return c

    for link in live_links(ordered):
        a, b = link["candidate_id"], link["target"]
        parent.setdefault(a, a)
        parent.setdefault(b, b)
        ra, rb = root(a), root(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    return Fold(states, sorted(conflicts), created, ordered, first_captured, parent)


# ---------------------------------------------------------------------------
# Registry tables and sections (§5.11) — fenced blocks are never sections
# ---------------------------------------------------------------------------

REGISTRY_REL = "3_resources/people/PEOPLE.md"


def section_headers(lines: list[str]) -> list[int]:
    """Indexes of `## ` headings outside fenced blocks."""
    return [i for i, (line, fenced) in enumerate(zip(lines, fenced_lines(lines)))
            if not fenced and line.startswith("## ")]


def section_bounds(lines: list[str], section: str) -> tuple[int, int] | None:
    headers = section_headers(lines)
    for pos, i in enumerate(headers):
        if lines[i].strip() == section.strip():
            end = headers[pos + 1] if pos + 1 < len(headers) else len(lines)
            return i, end
    return None


@dataclass
class RegistryTable:
    header_index: int
    headers: list[str]
    row_indexes: list[int]
    insert_at: int

    def row_index(self, lines: list[str], entity_id: str) -> int | None:
        for i in self.row_indexes:
            if table_cells(lines[i])[0].strip("*_` ").strip() == entity_id:
                return i
        return None


def registry_table(lines: list[str], section: str) -> RegistryTable | None:
    """The table under the `section` heading, read through `_common.registry_tables`."""
    for table in registry_tables(lines):
        if table.heading is not None and table.heading.strip() == section.strip() and table.headers:
            return RegistryTable(table.header_index, list(table.headers), list(table.row_indexes), table.end)
    return None


def render_row(headers: list[str], cells: dict) -> str:
    return "| " + " | ".join(str(cells.get(h, "") or "") for h in headers) + " |"


def _registry_lines(root: Path) -> tuple[Path, list[str]]:
    path = Path(root) / REGISTRY_REL
    return path, _read_text(path).split("\n")


def _row_present(root: Path, section: str, entity_id: str) -> bool:
    path = Path(root) / REGISTRY_REL
    if not path.exists():
        return False
    lines = _read_text(path).split("\n")
    table = registry_table(lines, section)
    return table is not None and table.row_index(lines, entity_id) is not None


def writable_registry_table(lines: list[str], section: str) -> RegistryTable | None:
    """The table under `section`, first rewritten in `lines` as one continuous
    table (§5.11): every write to a registry table starts here."""
    for table in registry_tables(lines):
        if table.heading is not None and table.heading.strip() == section.strip() and table.headers:
            table = compact_registry_table(lines, table)
            return RegistryTable(table.header_index, list(table.headers), list(table.row_indexes), table.end)
    return None


REMOVED_SECTION = "## Removed"
_REMOVED_TABLE = ("| Old ID | Kind | Successor | Date | Reason |", "|---|---|---|---|---|")


def _ensure_removed_table(lines: list[str]) -> None:
    """A registry older than the section gets it where the template has it: last."""
    if registry_table(lines, REMOVED_SECTION) is not None:
        return
    bounds = section_bounds(lines, REMOVED_SECTION)
    if bounds is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", REMOVED_SECTION, "", *_REMOVED_TABLE, ""]
        return
    at = bounds[1]
    while at - 1 > bounds[0] and not lines[at - 1].strip():
        at -= 1
    lines[at:at] = ["", *_REMOVED_TABLE]


def _row_insert(lines: list[str], section: str, entity_id: str, cells: dict) -> None:
    if section == REMOVED_SECTION:
        _ensure_removed_table(lines)
    table = writable_registry_table(lines, section)
    if table is None:
        raise EditDrift(f"registry section {section} has no table")
    if table.row_index(lines, entity_id) is not None:
        raise EditDrift(f"row {entity_id} already in {section}")
    lines.insert(table.insert_at, render_row(table.headers, cells))


def _row_delete(lines: list[str], section: str, entity_id: str) -> None:
    table = writable_registry_table(lines, section)
    index = None if table is None else table.row_index(lines, entity_id)
    if index is None:
        raise EditDrift(f"row {entity_id} not in {section}")
    del lines[index]


# ---------------------------------------------------------------------------
# Edits: apply, roll back, pre- and post-conditions (§5.6.2, §5.7)
# ---------------------------------------------------------------------------

def _file(root: Path, rel: str) -> Path:
    return Path(root) / rel


def _section_line_insert(lines: list[str], section: str, line: str) -> None:
    bounds = section_bounds(lines, section)
    if bounds is None:
        raise EditDrift(f"section {section} not found")
    start, end = bounds
    at = end
    while at - 1 > start and lines[at - 1].strip() == "":
        at -= 1
    if at == start + 1 and start + 1 < end and lines[start + 1].strip() == "":
        # An empty section keeps the blank line under its heading.
        at = start + 2
    lines.insert(at, line)


def _reference_pid(edit: dict) -> str | None:
    if edit["field"] == "people":
        return edit["item"]
    if edit["field"] == "tags" and str(edit["item"]).startswith("person/"):
        return edit["item"][len("person/"):]
    return None


_TEXT_EDIT_KINDS = ("body", "line-insert", "line-delete", "fm-add", "fm-remove")


MENTION_NOTE_RE = re.compile(r"^- \[\[([^\]|#\n]+)[|\]]")


def unmarked_mention_lines(text: str, note_id: str) -> list[str]:
    """Mention lines about `note_id` that carry no candidate marker.

    `/minder:mem:process` writes the line itself for a person it recognised by
    name, without a marker. When a candidate of that same person in that same
    note is attached later, the core's own line would be the second line about
    one mention — in the one place the owner reads about that person."""
    out = []
    for line in _lf(text).split("\n"):
        m = MENTION_NOTE_RE.match(line)
        if m and m.group(1) == note_id and not MARKER_RE.search(line):
            out.append(line)
    return out


def apply_text_edit(text: str, edit: dict) -> str:
    """One text edit applied to `text` in memory. Raises `EditDrift` when the text
    is not in the state the edit expects. An `fm-*` edit carrying
    `field_lines_after` writes those lines verbatim over `field_lines_before`."""
    kind = edit["kind"]
    if kind == "body":
        return apply_body_edit(text, edit)
    if kind in ("line-insert", "line-delete"):
        lines = text.split("\n")
        hits = [i for i, ln in enumerate(lines) if ln == edit["line"]]
        if kind == "line-insert":
            if hits:
                raise EditDrift(f"{edit['path']}: line already present")
            _section_line_insert(lines, edit["section"], edit["line"])
        else:
            if len(hits) != 1:
                raise EditDrift(f"{edit['path']}: expected the line once, found {len(hits)}")
            del lines[hits[0]]
        return "\n".join(lines)
    if kind in ("fm-add", "fm-remove"):
        if "field_lines_after" in edit:
            current = fm_field_lines(text, edit["field"])
            if current == edit["field_lines_after"]:
                return text
            if current != edit.get("field_lines_before"):
                raise EditDrift(f"{edit['path']}: field {edit['field']} is not as the edit expects")
            return fm_replace_field(text, edit["field"], edit["field_lines_after"])
        return (fm_add if kind == "fm-add" else fm_remove)(text, edit["field"], edit["item"])
    raise PeopleError("E_EDIT_KIND", f"{kind} is not a text edit")


def apply_edit(root: Path, edit: dict) -> None:
    """Apply one edit forwards. Raises `EditDrift` when the file is not in the
    state the edit expects; writes are UTF-8, LF. A rollback is never a mode of
    this function — it is a separate list of forward edits (`inverse_edits`)."""
    kind = edit["kind"]

    if kind in _TEXT_EDIT_KINDS:
        path = _file(root, edit["path"])
        text = _read_text(path)
        new = apply_text_edit(text, edit)
        if new != text:
            _write_text(path, new)
        return

    if kind in ("row-insert", "row-delete", "row-move"):
        path, lines = _registry_lines(root)
        if kind == "row-move":
            _row_delete(lines, edit["from_section"], edit["id"])
            _row_insert(lines, edit["to_section"], edit["id"], edit["to_cells"])
        elif kind == "row-insert":
            _row_insert(lines, edit["section"], edit["id"], edit["cells"])
        else:
            _row_delete(lines, edit["section"], edit["id"])
        _write_text(path, "\n".join(lines))
        return

    if kind == "profile-create":
        path = _file(root, edit["path"])
        if path.exists():
            raise EditDrift(f"{edit['path']}: profile already exists")
        _write_text(path, edit["content"])
        return

    if kind == "profile-delete":
        path = _file(root, edit["path"])
        if not path.exists():
            raise EditDrift(f"{edit['path']}: profile missing")
        if not _profile_unchanged(path, edit):
            raise EditDrift(f"{edit['path']}: the profile changed since the decision was made")
        path.unlink()
        return

    raise PeopleError("E_EDIT_KIND", f"unknown edit kind {kind!r}")


def _safe_text(root: Path, rel: str) -> str | None:
    path = _file(root, rel)
    try:
        return _read_text(path)
    except (OSError, UnicodeDecodeError):
        return None


def _live_row_present(root: Path, entity_id: str) -> bool:
    return any(_row_present(root, section, entity_id) for section in LIVE_PERSON_SECTIONS)


def removed_ids(root: Path) -> set[str]:
    """The `Old ID`s of `## Removed`."""
    path = _file(root, REGISTRY_REL)
    if not path.exists():
        return set()
    lines = _read_text(path).split("\n")
    table = registry_table(lines, "## Removed")
    if table is None:
        return set()
    return {table_cells(lines[i])[0].strip("*_` ").strip() for i in table.row_indexes}


def _profile_holds_person(root: Path, edit: dict) -> bool:
    """The profile exists and its frontmatter `id:` is the person of its path."""
    text = _safe_text(root, edit["path"])
    m = _PROFILE_PATH_RE.match(edit["path"])
    return text is not None and m is not None and fm_scalar(text, "id") == m.group(1)


def edit_applied(root: Path, edit: dict) -> bool:
    kind = edit["kind"]
    text = _safe_text(root, edit["path"]) if kind in _TEXT_EDIT_KINDS else None
    if kind in _TEXT_EDIT_KINDS and text is None:
        return False
    if kind == "body":
        return _body_applied(text, edit)
    if kind == "line-insert":
        return text.split("\n").count(edit["line"]) == 1
    if kind == "line-delete":
        return edit["line"] not in text.split("\n")
    if kind in ("fm-add", "fm-remove"):
        if "field_lines_after" in edit and fm_field_lines(text, edit["field"]) == edit["field_lines_after"]:
            return True
        # The field is a list others write to as well: once it moved on, this
        # edit answers for its own item only.
        try:
            items = fm_items(text, edit["field"]) or []
        except PeopleError:
            return False
        return (edit["item"] in items) == (kind == "fm-add")
    if kind == "row-insert":
        # A row moved to Stale People is still the row; an id retired since is
        # superseded, not re-inserted.
        return edit["id"] in removed_ids(root) or _live_row_present(root, edit["id"])
    if kind == "row-delete":
        return not _live_row_present(root, edit["id"])
    if kind == "row-move":
        return (_row_present(root, edit["to_section"], edit["id"])
                and not _row_present(root, edit["from_section"], edit["id"]))
    if kind == "profile-create":
        return _profile_holds_person(root, edit)
    if kind == "profile-delete":
        return not _file(root, edit["path"]).exists()
    return False


def edit_applicable(root: Path, edit: dict) -> bool:
    kind = edit["kind"]
    text = _safe_text(root, edit["path"]) if kind in _TEXT_EDIT_KINDS else None
    if kind in _TEXT_EDIT_KINDS and text is None:
        return False
    if kind == "body":
        return _body_count(text, edit, "before") == edit["count"]
    if kind == "line-insert":
        lines = text.split("\n")
        return edit["line"] not in lines and section_bounds(lines, edit["section"]) is not None
    if kind == "line-delete":
        return text.split("\n").count(edit["line"]) == 1
    if kind in ("fm-add", "fm-remove"):
        if _split_frontmatter(text) is None:
            return False
        if "field_lines_after" in edit:
            return fm_field_lines(text, edit["field"]) == edit.get("field_lines_before")
        try:
            items = fm_items(text, edit["field"]) or []
        except PeopleError:
            return False
        return kind == "fm-add" or edit["item"] in items
    if kind == "row-insert":
        path = _file(root, REGISTRY_REL)
        if not path.exists():
            return False
        lines = _read_text(path).split("\n")
        return (registry_table(lines, edit["section"]) is not None
                and not _live_row_present(root, edit["id"]))
    if kind == "row-delete":
        return _row_present(root, edit["section"], edit["id"])
    if kind == "row-move":
        return _row_present(root, edit["from_section"], edit["id"])
    if kind == "profile-create":
        return not _file(root, edit["path"]).exists()
    if kind == "profile-delete":
        path = _file(root, edit["path"])
        return path.exists() and _profile_unchanged(path, edit)
    return False


def _profile_unchanged(path: Path, edit: dict) -> bool:
    """Whether the file still is the one the decision was made against. A delete
    can be applied hours later, and by then the owner may have written into the
    profile; their words are not ours to drop on an old decision's word."""
    return hashlib.sha256(path.read_bytes()).hexdigest() == edit.get("sha256")


def _edit_files(edit: dict) -> list[str]:
    if edit["kind"] in ("row-insert", "row-delete", "row-move"):
        return [REGISTRY_REL]
    return [edit["path"]]


def decision_status(root: Path, decision: dict, resolve_pid=None) -> str:
    """`applied`, `not_applied` or `drift`, checked in that order (§5.7). Person
    ids in the edits first move to their live successor through `resolve_pid`;
    a chain that reaches no single live identity is drift.

    An edit's pre-condition is read on the files as the decision's earlier
    edits leave them — the order `apply-pending` finishes an interrupted
    decision in (§9.1) — so the check runs on a scratch copy of those files.

    Edits are applied in order, so an interruption leaves the first ones done and
    the rest not. A body edit that is not there while a field or a line written
    after it is was taken back by hand: that is `drift`, and nothing repeats it."""
    edits = decision.get("edits") or []
    if resolve_pid is not None:
        try:
            edits = translate_edits(edits, resolve_pid)
        except PeopleError:
            return "drift"
    done = [edit_applied(root, e) for e in edits]
    if all(done):
        return "applied"
    if any(ok and e["kind"] != "body" for ok, e in list(zip(done, edits))[done.index(False):]):
        return "drift"
    with tempfile.TemporaryDirectory(prefix="people-status-") as tmp:
        scratch = Path(tmp)
        for rel in sorted({rel for e in edits for rel in _edit_files(e)}):
            source = _file(root, rel)
            if source.is_file():
                target = scratch / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
        for edit in edits:
            if edit_applied(scratch, edit):
                continue
            if not edit_applicable(scratch, edit):
                return "drift"
            try:
                apply_edit(scratch, edit)
            except PeopleError:
                return "drift"
    return "not_applied"


# ---------------------------------------------------------------------------
# Recognition (§7.2) and the auto-create rule (§15.1)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PersonRecord:
    """A registry person as recognition and the create rule see it."""
    id: str
    name: str
    aliases: tuple = ()
    owner: bool = False


def _norm_words(text: str) -> str:
    return " ".join(norm(text).split())


def recognize(people: list[PersonRecord], name_display: str, surname: str | None = None,
              dismissed_keys=(), variants: NameVariants | None = None) -> dict:
    """`exact` — people whose first key and surname stem match, or whose learned
    alias equals the written name; `compatible` — people with the same first key.
    The surname is read only from `surname`; the owner is never a match."""
    tokens = (name_display or "").split()
    if not tokens:
        raise ValueError("recognize needs a non-empty name_display")
    fk = first_key(tokens[0], variants)
    candidates = [p for p in people if not p.owner]
    keys = {p.id: person_keys(p.name, variants) for p in candidates}
    compatible = sorted(p.id for p in candidates if keys[p.id][0] == fk)
    exact: list[str] = []
    repeat = False
    if surname:
        stem = surname_stem(surname, variants)
        written = _norm_words(name_display)
        exact = sorted({
            p.id for p in candidates
            if (p.id in compatible and keys[p.id][1] == stem)
            or any(_norm_words(alias) == written for alias in p.aliases)
        })
        repeat = f"{fk}|{stem}" in set(dismissed_keys)
    return {"exact": exact, "compatible": compatible, "dismissed_repeat": repeat}


def occurrence_name(occ: dict) -> tuple[str | None, str | None, str | None]:
    """`(first name, surname, full display)` of an occurrence. A two-token
    `name_display` already carries the surname; otherwise `surname_display`
    supplies it; without either there is no full name."""
    tokens = (occ.get("name_display") or "").split()
    if not tokens:
        return None, None, None
    if len(tokens) >= 2:
        return tokens[0], tokens[-1], " ".join(tokens)
    surname = (occ.get("surname_display") or "").strip()
    if surname:
        return tokens[0], surname.split()[-1], f"{tokens[0]} {surname}"
    return tokens[0], None, None


_R7_FLAGS = ("namesake_suspect", "stt_suspect", "not_person_suspect")
AUTO_CREATE_RULES = ("R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8")


def create_eligible(occurrences: list[dict], links: list[dict], registry: list[PersonRecord],
                    removed_ids: list[str], variants: NameVariants | None = None) -> dict:
    """Whether a cluster becomes a person without the owner (§15.1).

    `registry` is every live row including the owner's (a relative sharing the
    owner's surname is exactly the case the owner decides); `removed_ids` are the
    `Old ID`s of `## Removed`. Failed rules come back in rule order."""
    def full_name_in_quote(o: dict) -> bool:
        _, _, display = occurrence_name(o)
        return bool(display and o.get("quote")
                    and name_pattern(display, variants).search(o["quote"]))

    r1 = [o for o in occurrences
          if o.get("captured_by") == "process"
          and o.get("quote_origin") in ("transcript", "note")
          and full_name_in_quote(o)]
    r2 = [o for o in r1 if (o.get("role_hint") or "").strip() and (o.get("org_hint") or "").strip()]
    chosen = (r2 or r1 or [o for o in occurrences if occurrence_name(o)[1]] or occurrences or [None])[0]

    failed: list[str] = []
    if not r1:
        failed.append("R1")
    elif not r2:
        failed.append("R2")

    first, surname, _ = occurrence_name(chosen) if chosen else (None, None, None)
    surnames: list[tuple[str, str]] = []
    for occ in occurrences:
        occ_first, occ_surname, _ = occurrence_name(occ)
        if occ_surname and (occ_first, occ_surname) not in surnames:
            surnames.append((occ_first, occ_surname))
    registry_keys = [person_keys(p.name, variants) for p in registry]
    removed = [old for old in removed_ids if old]
    r3 = r4 = r5 = False
    for occ_first, occ_surname in surnames:
        fk = first_key(occ_first, variants)
        stem = surname_stem(occ_surname, variants)
        r3 = r3 or any(k[1] is not None and k[1] == stem for k in registry_keys)
        r4 = r4 or any(k[0] == fk and k[1] is not None
                       and levenshtein(k[1], stem) <= SURNAME_DISTANCE_MAX for k in registry_keys)
        proposed = identity_slug(f"{occ_first} {occ_surname}", max_len=None, fallback=False)
        for old in removed:
            parts = old.split("-")
            if proposed and (old == proposed or old.startswith(proposed + "-")):
                r5 = True
            # Any segment after the first may be the surname: an id can carry a
            # patronymic (`maria-ivanovna-sidorova`) or a role suffix, and a
            # forgotten person reappearing is what this rule exists to prevent.
            elif (len(parts) >= 2 and first_key(parts[0], variants) == fk
                  and any(surname_stem(part, variants) == stem for part in parts[1:])):
                r5 = True
    failed += [rule for rule, hit in (("R3", r3), ("R4", r4), ("R5", r5)) if hit]
    if any(link.get("role_conflict") is True for link in live_links(links)):
        failed.append("R6")
    if any((o.get("flags") or {}).get(name) for o in occurrences for name in _R7_FLAGS):
        failed.append("R7")
    if first is None or not identity_slug(f"{first} {surname or ''}", max_len=None, fallback=False):
        failed.append("R8")

    return {"eligible": not failed, "failed_rules": failed, "occurrence": chosen if r1 else None}


# ---------------------------------------------------------------------------
# Inverse edits for `detach` (§5.6.2 «`detach` хранит свои правки»)
# ---------------------------------------------------------------------------

_PROFILE_PATH_RE = re.compile(rf"^3_resources/people/({_PID_CHARS})\.md$")
_BODY_PID_RE = re.compile(rf"\[\[({_PID_CHARS})(?:\\?\||\]\])|\*\*@({_PID_CHARS})\*\*")


def _edit_pids(edit: dict) -> set[str]:
    pids: set[str] = set()
    kind = edit["kind"]
    if kind == "body":
        for side in ("before", "after"):
            for m in _BODY_PID_RE.finditer(edit[side]):
                pids.add(m.group(1) or m.group(2))
    if kind in ("fm-add", "fm-remove"):
        pid = _reference_pid(edit)
        if pid:
            pids.add(pid)
    if "path" in edit:
        m = _PROFILE_PATH_RE.match(edit["path"])
        if m:
            pids.add(m.group(1))
    return pids


def _translate_edit(edit: dict, mapping: dict[str, str]) -> dict:
    out = dict(edit)
    for old, new in mapping.items():
        if out["kind"] == "body":
            for side in ("before", "after"):
                out[side] = (out[side].replace(f"[[{old}|", f"[[{new}|")
                             .replace(f"[[{old}\\|", f"[[{new}\\|")
                             .replace(f"[[{old}]]", f"[[{new}]]")
                             .replace(f"**@{old}**", f"**@{new}**"))
        if out["kind"] in ("fm-add", "fm-remove"):
            if out["field"] == "people" and out["item"] == old:
                out["item"] = new
            elif out["field"] == "tags" and out["item"] == f"person/{old}":
                out["item"] = f"person/{new}"
        if "path" in out and out["path"] == f"3_resources/people/{old}.md":
            out["path"] = f"3_resources/people/{new}.md"
    return out


def translate_edits(edits: list[dict], resolve_pid) -> list[dict]:
    """`edits` with every person id moved to its terminal live successor. The
    resolver raises `EditDrift` for a chain through a split."""
    mapping: dict[str, str] = {}
    for edit in edits:
        for pid in sorted(_edit_pids(edit)):
            if pid not in mapping:
                mapping[pid] = resolve_pid(pid)
    mapping = {old: new for old, new in mapping.items() if new != old}
    return [_translate_edit(e, mapping) for e in edits] if mapping else list(edits)


def _items_left(edit: dict) -> tuple[bool, list[str] | None]:
    """`(known, items)`: the field's items as `edit` left them, computed from the
    lines it recorded; `known` is False for an edit without recorded lines."""
    if "field_lines_before" not in edit:
        return False, None
    lines = edit["field_lines_before"]
    text = "---\n" + "".join(line + "\n" for line in lines) + "---\n"
    forward = fm_add if edit["kind"] == "fm-add" else fm_remove
    try:
        return True, fm_items(forward(text, edit["field"], edit["item"]), edit["field"])
    except PeopleError:
        return False, None


def _inverse_fm_edit(edit: dict, text: str | None, attached: dict[str, set[str]]) -> dict | None:
    kind = "fm-remove" if edit["kind"] == "fm-add" else "fm-add"
    inverse = {"kind": kind, "path": edit["path"], "field": edit["field"], "item": edit["item"]}
    if text is None:
        return inverse
    try:
        current = fm_items(text, edit["field"])
    except PeopleError:
        return inverse
    if edit["kind"] == "fm-add":
        pid = _reference_pid(edit)
        if pid and _still_held(edit["path"], text, pid, attached):
            return None
    elif edit["item"] in (current or []):
        return None
    known, left = _items_left(edit)
    if known and current == left:
        inverse["field_lines_after"] = list(edit["field_lines_before"])
    return inverse


def inverse_edits(root: Path, edits: list[dict], attached: dict[str, set[str]] | None = None,
                  resolve_pid=None, person: str | None = None,
                  introduced=frozenset()) -> list[dict]:
    """Forward edits that return files to the state before `edits` were applied
    (§5.6.2 «`detach` хранит свои правки»).

    Person ids first move to their terminal live successor through
    `resolve_pid`. `attached` maps the other candidates linked to the same
    person to their files; `_still_held` says when they keep an id in
    `people:`/`tags:`. A field whose value is still what the reversed edit left
    gets its recorded lines back verbatim; otherwise the item is removed or added
    alone. `introduced` holds `(path, field, item)` a decision of the journal
    added: when nothing holds `person` there, that id leaves the field even
    if the reversed decision did not add it. A registry row or profile a `create`
    wrote is not reversed; a deleted profile cannot be. Every edit carries the
    field lines it finds, as the edits before it leave the file."""
    translated = translate_edits(edits, resolve_pid) if resolve_pid else list(edits)
    resolve = resolve_pid or (lambda pid: pid)
    attached = attached or {}
    texts: dict[str, str | None] = {}
    out: list[dict] = []

    def text_of(rel: str) -> str | None:
        if rel not in texts:
            texts[rel] = _safe_text(root, rel)
        return texts[rel]

    def emit(edit: dict) -> None:
        if edit["kind"] in _TEXT_EDIT_KINDS:
            text = text_of(edit["path"])
            if text is not None:
                if edit["kind"] in ("fm-add", "fm-remove"):
                    edit["field_lines_before"] = fm_field_lines(text, edit["field"])
                texts[edit["path"]] = apply_text_edit(text, edit)
        out.append(edit)

    for edit in reversed(translated):
        kind = edit["kind"]
        if kind == "body":
            inverse = invert_body_edit(edit)
            text = text_of(edit["path"])
            carried = None
            if text is not None:
                # Places the owner already took back by hand need nothing.
                back = _body_count(text, edit, "before")
                if back and _body_count(text, inverse, "before") == edit["count"] - back:
                    if back == edit["count"]:
                        continue
                    inverse["count"] -= back
            if text is not None and _body_count(text, inverse, "before") != inverse["count"]:
                carried = _carried_body_edits(text, inverse)
            for one in carried or [inverse]:
                emit(one)
        elif kind == "line-insert":
            text = text_of(edit["path"])
            if text is None or edit["line"] in text.split("\n"):
                emit(dict(edit, kind="line-delete"))
        elif kind == "line-delete":
            emit(dict(edit, kind="line-insert"))
        elif kind in ("fm-add", "fm-remove"):
            inverse = _inverse_fm_edit(edit, text_of(edit["path"]), attached)
            if inverse is not None:
                emit(inverse)
        elif kind in ("row-insert", "profile-create"):
            continue
        elif kind == "row-delete":
            emit({"kind": "row-insert", "section": edit["section"], "id": edit["id"],
                  "cells": edit["cells"]})
        elif kind == "row-move":
            emit({"kind": "row-move", "id": edit["id"],
                  "from_section": edit["to_section"], "from_cells": edit["to_cells"],
                  "to_section": edit["from_section"], "to_cells": edit["from_cells"]})
        elif kind == "profile-delete":
            raise PeopleError("E_IRREVERSIBLE",
                              f"restore with: git show {edit['git_ref']}:{edit['path']}")
        else:
            raise PeopleError("E_EDIT_KIND", f"unknown edit kind {kind!r}")

    if person:
        target = resolve(person)

        def moved(field_name: str, item: str) -> str:
            if field_name == "people":
                return resolve(item)
            if field_name == "tags" and item.startswith("person/"):
                return "person/" + resolve(item[len("person/"):])
            return item

        wanted = {(rel, field_name, moved(field_name, item)) for rel, field_name, item in introduced}
        paths: list[str] = []
        for edit in translated:
            rel = edit.get("path")
            if (edit["kind"] in _TEXT_EDIT_KINDS and rel and not _PROFILE_PATH_RE.match(rel)
                    and rel not in paths):
                paths.append(rel)
        for rel in paths:
            for field_name, item in (("people", target), ("tags", f"person/{target}")):
                if (rel, field_name, item) not in wanted:
                    continue
                if any(o["kind"] == "fm-remove" and o.get("path") == rel and o["field"] == field_name
                       and o["item"] == item for o in out):
                    continue
                text = text_of(rel)
                if text is None or item not in _safe_items(text, field_name):
                    continue
                if _still_held(rel, text, target, attached):
                    continue
                emit({"kind": "fm-remove", "path": rel, "field": field_name, "item": item})
    return out


# ---------------------------------------------------------------------------
# Policy (§5.10), mention counts (§13), registry rows
# ---------------------------------------------------------------------------

LIVE_ROOTS = ("_records", "1_projects", "2_areas", "3_resources", "4_archive")
PROFILE_DIR = "3_resources/people"
BUFFER_REL = "_system/state/people-candidates.jsonl"
JOURNAL_REL = "_system/state/people-resolutions.jsonl"
POLICY_REL = "_system/state/insights-config.yaml"
# How many unresolved `person-cluster` items the queue may hold (SDD §15.4):
# enough for the owner to see who is waiting, few enough for the file to be read.
QUEUE_OPEN_MAX = 50
# How many M1 judgments one lint run makes (SDD §15.5); the rest wait for the next.
JUDGE_MAX = 40
HISTORICAL_DEFAULT = "recurring"
POLICY_DEFAULTS = {"create": "auto", "attach_context": "journal",
                   "historical": HISTORICAL_DEFAULT, "queue_open_max": QUEUE_OPEN_MAX}
POLICY_VALUES = ("auto", "journal")
HISTORICAL_VALUES = ("all", "recurring")
LIVE_PERSON_SECTIONS = ("## People", "## Stale People")
_CREATED_LINE_RE = re.compile(r"^created:\s*['\"]?([0-9]{4}-[0-9]{2}-[0-9]{2})")
_NOT_PROFILE_NAMES = ("PEOPLE.md", "README.md")


def load_policy(root: Path) -> tuple[dict, list[str]]:
    """The owner's `people:` automation policy and any value it could not use.
    A missing file, section or key is the default; an unknown value is the
    default plus a report."""
    policy = dict(POLICY_DEFAULTS)
    invalid: list[str] = []
    path = Path(root) / POLICY_REL
    if not path.exists():
        return policy, invalid
    try:
        data = yaml.safe_load(_read_text(path)) or {}
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        return policy, [f"{POLICY_REL}: unreadable ({exc.__class__.__name__})"]
    section = data.get("people") if isinstance(data, dict) else None
    if section is None:
        return policy, invalid
    if not isinstance(section, dict):
        return policy, [f"{POLICY_REL}: people is not a mapping"]
    for key in POLICY_DEFAULTS:
        value = section.get(key)
        if value is None:
            continue
        if key == "queue_open_max":
            if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                policy[key] = value
            else:
                invalid.append(f"{POLICY_REL}: people.{key}: {value!r} is not a positive integer")
            continue
        allowed = HISTORICAL_VALUES if key == "historical" else POLICY_VALUES
        if value in allowed:
            policy[key] = value
        else:
            invalid.append(f"{POLICY_REL}: people.{key}: {value!r} is not one of {allowed}")
    return policy, invalid


def _corpus_files(root: Path) -> list[str]:
    out: list[str] = []
    for top in LIVE_ROOTS:
        base = Path(root) / top
        if base.is_dir():
            out.extend(p.relative_to(root).as_posix() for p in base.rglob("*.md") if p.is_file())
    return sorted(out)


def _frontmatter_created(text: str) -> str | None:
    split = _split_frontmatter(text)
    if split is None:
        return None
    for line in split[0][1:-1]:
        m = _CREATED_LINE_RE.match(line)
        if m:
            return m.group(1)
    return None


def _safe_items(text: str, field_name: str) -> list[str]:
    try:
        return fm_items(text, field_name) or []
    except PeopleError:
        return []


def count_mentions(root: Path) -> dict[str, tuple[int, str | None]]:
    """Files whose `people:` holds an id, and the latest `created` among them,
    across records and PARA outside the profiles directory."""
    counts: dict[str, int] = {}
    last: dict[str, str | None] = {}
    for rel in _corpus_files(root):
        if rel.startswith(PROFILE_DIR + "/"):
            continue
        text = _safe_text(root, rel)
        if text is None:
            continue
        created = _frontmatter_created(text)
        for pid in set(_safe_items(text, "people")):
            counts[pid] = counts.get(pid, 0) + 1
            if created and (last.get(pid) is None or created > last[pid]):
                last[pid] = created
            last.setdefault(pid, None)
    return {pid: (n, last.get(pid)) for pid, n in counts.items()}


@dataclass
class LiveRow:
    section: str
    id: str
    cells: dict[str, str]
    headers: list[str]


def live_registry_rows(root: Path) -> list[LiveRow]:
    """Rows of `## People` and `## Stale People`; the owner's section is not a
    person row. Fenced blocks are never sections."""
    path = Path(root) / REGISTRY_REL
    if not path.exists():
        return []
    lines = _read_text(path).split("\n")
    rows: list[LiveRow] = []
    for section in LIVE_PERSON_SECTIONS:
        table = registry_table(lines, section)
        if table is None:
            continue
        for i in table.row_indexes:
            cells = table_cells(lines[i])
            entity = cells[0].strip("*_` ").strip()
            if not entity or _PLACEHOLDER_ROW_RE.match(entity):
                continue
            rows.append(LiveRow(section, entity, dict(zip(table.headers, cells)), table.headers))
    return rows


def registry_people(root: Path, rows: list[LiveRow]) -> list[PersonRecord]:
    """Live rows plus the owner's row: the set a new surname is compared against
    (a relative sharing the owner's surname is the owner's to decide)."""
    people = [PersonRecord(row.id, row.cells.get("Name", ""), owner=False) for row in rows]
    path = Path(root) / REGISTRY_REL
    if path.is_file():
        lines = _read_text(path).split("\n")
        table = registry_table(lines, "## Owner")
        if table is not None:
            for i in table.row_indexes:
                cells = dict(zip(table.headers, table_cells(lines[i])))
                if REGISTRY_ID_SHAPE.match(cells.get("ID", "")):
                    people.append(PersonRecord(cells["ID"], cells.get("Name", ""), owner=True))
    return people


def namesake_surnames(people: list[PersonRecord], pid: str | None, person_name: str,
                      surname: str | None, profile: str | None) -> tuple[list[str], list[str]]:
    """What `names_namesake` compares: the surnames the person goes by — of the
    registry, of the mention, of the profile's aliases — and those of everybody
    else in the registry with the same first name."""
    own = person_name.split()[1:] + ([surname] if surname else [])
    for alias in _safe_items(profile or "", "aliases"):
        own += alias.split()[1:]
    key = person_keys(person_name)[0]
    others = [p.name.split()[-1] for p in people
              if p.id != pid and len(p.name.split()) > 1 and person_keys(p.name)[0] == key]
    return own, others


_PLACEHOLDER_ROW_RE = re.compile(r"^(?:[\s\-—–.·]*|\(.*\)|_\(.*\)_)$")
_ID_ROW_RE = re.compile(r"^\|\s*([^|\s]+)\s*\|")


def unread_registry_rows(root: Path, rows: list[LiveRow]) -> list[str]:
    """Ids of `| {id} |` lines of `## People`/`## Stale People` that `rows` does
    not hold as many times as the section does (§5.11 coverage). Counted from the
    raw lines by the section rule alone — never through the table reader it checks."""
    path = Path(root) / REGISTRY_REL
    if not path.exists():
        return []
    lines = _read_text(path).split("\n")
    fenced = fenced_lines(lines)
    read: dict[tuple[str, str], int] = {}
    for row in rows:
        read[(row.section, row.id)] = read.get((row.section, row.id), 0) + 1
    unread: list[str] = []
    for section in LIVE_PERSON_SECTIONS:
        bounds = section_bounds(lines, section)
        if bounds is None:
            continue
        seen: dict[str, int] = {}
        for i in range(bounds[0] + 1, bounds[1]):
            m = _ID_ROW_RE.match(lines[i])
            if fenced[i] or m is None or not REGISTRY_ID_SHAPE.match(m.group(1)):
                continue
            pid = m.group(1)
            seen[pid] = seen.get(pid, 0) + 1
            if seen[pid] > read.get((section, pid), 0):
                unread.append(pid)
    return unread


def successor_resolver(root: Path):
    """`pid -> terminal live successor` by the registry's retirement rows, using
    the identity audit's own walk. Raises `EditDrift` when the chain reaches no
    single live identity (a split names its successors); an id the registry does
    not know resolves to itself."""
    from _common import parse_people_registry  # lazy: keeps imports one-way
    from identity_audit import resolve_identity

    registry = parse_people_registry(Path(root))

    def resolve(pid: str) -> str:
        entry = registry.get(pid)
        if entry is None:
            return pid
        if entry.category == "consolidated" and entry.kind in ("void", "forget"):
            return pid  # nothing succeeds it: the id itself is what its edits name
        result = resolve_identity(entry, registry)
        if result.terminal:
            return result.terminal
        last = registry.get(result.chain[-1]) if result.chain else None
        if last is not None and last.category == "consolidated" and last.kind in ("void", "forget"):
            return last.entity_id  # the chain ends at an id nothing succeeds
        if len(result.successors) > 1:
            raise EditDrift(f"{pid} was split; link the fragment again to one of its successors",
                            successors=list(result.successors))
        raise EditDrift(f"{pid} resolves to no live identity: {result.detail}",
                        chain=list(result.chain))

    return resolve


def _provenance(root: Path, created: set[str]) -> set[str]:
    from _common import parse_people_registry
    from identity_audit import resolve_identity

    registry = parse_people_registry(Path(root))
    known = set(created)
    changed = True
    while changed:
        changed = False
        for entry in registry.values():
            if entry.category != "consolidated" or entry.kind not in ("merge", "rename", "split"):
                continue
            if entry.entity_id not in known:
                continue
            targets: list[str] = []
            for successor in entry.successors or ((entry.successor,) if entry.successor else ()):
                successor_entry = registry.get(successor)
                if successor_entry is None:
                    continue
                terminal = resolve_identity(successor_entry, registry).terminal
                if terminal:
                    targets.append(terminal)
            for target in targets:
                if target not in known:
                    known.add(target)
                    changed = True
    return known


# ---------------------------------------------------------------------------
# check (§9.9)
# ---------------------------------------------------------------------------

GATE_CLASSES = (
    "marker-without-occurrence", "pending-without-occurrence", "occurrence-without-surface",
    "marker-misplaced", "state-form-mismatch", "registry-row-without-provenance",
    "registry-rows-unread",
)
STATE_ACTIONS = ("attach", "create", "dismiss", "forget", "detach")
BACKFILL_PENDING_ADDRESS = "people_backfill.py status"


def gate_failed(result: dict) -> bool:
    return any(cls in GATE_CLASSES and addresses for cls, addresses in result.items())


def _default_backfill_status():
    import people_backfill  # type: ignore  # lazy: people_backfill imports this module
    return people_backfill.status


def _label_key(text: str) -> str:
    return text.strip().lower().replace("ё", "е")


def decision_statuses(root: Path, ordered: list[dict], resolve_pid=None) -> list[tuple[dict, str]]:
    """`decision_status` of every live decision, read against the journal's order.
    A run that stops leaves only the end of the journal unapplied: a decision
    with nothing of it in the files, though a later one stands, was taken back by
    hand and is `drift`."""
    out: list[tuple[dict, str]] = []
    later_stands = False
    for d in reversed(live_decisions(ordered)):
        status = decision_status(root, d, resolve_pid)
        if status == "not_applied" and later_stands:
            status = "drift"
        later_stands = later_stands or (status == "applied" and bool(d.get("edits")))
        out.append((d, status))
    return out[::-1]


def live_decisions(ordered: list[dict]) -> list[dict]:
    """The decisions `check` and `apply-pending` look at (§5.7). Not live: one
    a later `detach`/`unlink` reverses; a terminal decision a later terminal of
    the same candidate follows with no `detach` between; a `detach` or `correct`
    any later terminal of the same candidate follows; a `forget` with a candidate; and
    `link`, `unlink`, `propose`, `judge`, `create basis legacy`, which carry no edits.
    When the `create` that carries a person's row and profile is not live, those
    two edits are checked on the earliest live `create` of the same person."""
    ordered = sorted(ordered, key=lambda d: d.get("ts", ""))
    reversed_ids = {d.get("reverses") for d in ordered
                    if d.get("action") in ("detach", "unlink") and d.get("reverses")}
    not_live: set[str] = set()
    last_terminal: dict[str, str] = {}
    detaches: dict[str, list[str]] = {}
    for d in ordered:
        cid, action = d.get("candidate_id"), d.get("action")
        if cid is None:
            continue
        if action in TERMINAL_ACTIONS:
            if cid in last_terminal:
                not_live.add(last_terminal[cid])
            last_terminal[cid] = d["decision_id"]
            not_live.update(detaches.pop(cid, []))
        elif action == "detach":
            last_terminal.pop(cid, None)
            detaches.setdefault(cid, []).append(d["decision_id"])
        elif action == "correct":
            detaches.setdefault(cid, []).append(d["decision_id"])
    live: list[dict] = []
    for d in ordered:
        action = d.get("action")
        if d["decision_id"] in reversed_ids or d["decision_id"] in not_live:
            continue
        if action == "forget" and d.get("candidate_id") is not None:
            continue
        if action in ("link", "unlink", "propose", "judge"):
            continue
        if action == "create" and d.get("basis") == "legacy":
            continue
        live.append(d)

    carriers: dict[str, tuple[str, list[dict]]] = {}
    for d in ordered:
        if d.get("action") != "create" or d.get("basis") == "legacy":
            continue
        carried = [e for e in d.get("edits") or [] if e.get("kind") in ("row-insert", "profile-create")]
        if carried and d.get("target") not in carriers:
            carriers[d["target"]] = (d["decision_id"], carried)
    live_ids = {d["decision_id"] for d in live}
    for target, (carrier_id, carried) in carriers.items():
        if carrier_id in live_ids:
            continue
        for i, d in enumerate(live):
            if d.get("action") == "create" and d.get("target") == target:
                own = [e for e in d.get("edits") or [] if e not in carried]
                live[i] = dict(d, edits=carried + own)
                break
    return live


def check(root: Path, scope: str = "all", files: list[str] | None = None,
          registry_before: list[str] | None = None, backfill_status=None,
          variants: NameVariants | None = None) -> dict[str, list[str]]:
    """Consistency classes (§9.9) as `{class: sorted addresses}`, empty classes
    omitted. `scope="files"` checks only the process gate classes, on `files`,
    and reports registry rows only for ids absent from `registry_before`."""
    root = Path(root)
    if scope not in ("all", "files"):
        raise ValueError(f"unknown scope {scope!r}")
    found: dict[str, set[str]] = {}

    def report(cls: str, address: str) -> None:
        found.setdefault(cls, set()).add(address)

    occurrences = [o for o in read_jsonl(root / BUFFER_REL) if o.get("schema") == 2]
    decisions = [d for d in read_jsonl(root / JOURNAL_REL) if d.get("schema") == 1]
    by_cid: dict[str, dict] = {}
    for occ in sorted(occurrences, key=lambda o: o.get("captured_at") or ""):
        by_cid.setdefault(occ["candidate_id"], occ)
    resolver = successor_resolver(root)
    folded = fold(occurrences, decisions, resolve_pid=resolver)
    names = variants if variants is not None else default_variants()

    if scope == "all":
        scan = _corpus_files(root)
    else:
        scan = sorted({f for f in (files or []) if (root / f).is_file()})
    scan_set = set(scan)

    last_state_decision: dict[str, dict] = {}
    for d in folded.decisions:
        if d.get("candidate_id") and d.get("action") in STATE_ACTIONS:
            last_state_decision[d["candidate_id"]] = d

    rows = live_registry_rows(root)
    people = registry_people(root, rows)
    name_of = {p.id: p.name for p in people}
    surnames: dict[tuple[str, str | None], tuple[list[str], list[str]]] = {}
    signed: dict[str, list[tuple[str, bool]]] = {}  # {cid: (file, a namesake's place?)}

    texts: dict[str, str] = {}
    for rel in scan:
        text = _safe_text(root, rel)
        if text is None:
            continue
        texts[rel] = text
        spans = forbidden_spans(text)
        marked: set[str] = set()
        for m in MARKER_RE.finditer(text):
            cid = m.group(1)
            marked.add(cid)
            if cid not in by_cid:
                report("marker-without-occurrence", f"{rel}:{cid}")
            if _overlaps(m.start(), m.end(), spans):
                report("marker-misplaced", f"{rel}:{cid}")
        for cid in _safe_items(text, "people_pending"):
            if cid not in by_cid:
                report("pending-without-occurrence", f"{rel}:{cid}")

        if rel.startswith(PROFILE_DIR + "/"):
            continue
        for cid in sorted(marked):
            occ = by_cid.get(cid)
            if occ is None:
                continue
            last = last_state_decision.get(cid)
            if last is not None and decision_status(root, last, resolver) != "applied":
                continue
            state = folded.states.get(cid) or CandidateState(cid)
            forms = marker_forms(text, cid, occ["name_display"], names)
            if state.state in ("DISMISSED", "FORGOTTEN"):
                mismatch = bool(forms)
            elif state.state == "OPEN":
                mismatch = any(f.state != "open" for f in forms)
            else:
                mismatch = False
                for form in forms:
                    if form.state != "attached":
                        mismatch = True
                        break
                    if form.pid != state.pid:
                        try:
                            same = resolver(form.pid) == resolver(state.pid)
                        except PeopleError:
                            same = False
                        if not same:
                            mismatch = True
                            break
            if mismatch:
                report("state-form-mismatch", f"{rel}:{cid}")
                continue
            if (cid, state.pid) not in surnames:
                surnames[cid, state.pid] = namesake_surnames(
                    people, state.pid, name_of.get(state.pid) or occ["name_display"], occ.get("surname_display"),
                    _safe_text(root, f"{PROFILE_DIR}/{state.pid}.md") if state.pid else None)
            own, others = surnames[cid, state.pid]
            for form in forms:
                word = next_surname(text, form.end)
                signed.setdefault(cid, []).append((rel, bool(word) and names_namesake(word, own, others)))

    for cid, places in signed.items():
        # An open mention whose every place names that surname is about that very
        # person, and its question says so; a mixed one would sign them all.
        if (folded.states.get(cid) or CandidateState(cid)).state != "OPEN" or not all(n for _, n in places):
            for rel, namesake in places:
                if namesake:
                    report("marker-on-namesake", f"{rel}:{cid}")

    for cid, occ in by_cid.items():
        occ_files = occ.get("files") or []
        cstate = folded.states.get(cid)
        if cstate is not None and cstate.state in ("DISMISSED", "FORGOTTEN"):
            continue  # a dismissal or a forget removes the surface by design
        if occ.get("captured_by") == "process":
            if scope == "files" and not scan_set.intersection(occ_files):
                continue
            token = marker(cid)
            surfaced = False
            for rel in occ_files:
                text = texts.get(rel) if rel in texts else _safe_text(root, rel)
                if text is not None and (token in text or cid in _safe_items(text, "people_pending")):
                    surfaced = True
                    break
            if not surfaced:
                report("occurrence-without-surface", cid)

    status_fn = backfill_status if backfill_status is not None else _default_backfill_status()
    backfill = None if status_fn is None else status_fn(root)
    for pid in unread_registry_rows(root, rows):
        report("registry-rows-unread", pid)
    if backfill is None or backfill.registry_converted:
        before = set(registry_before) if registry_before is not None else None
        provenance = _provenance(root, set(folded.created_ids))
        for row in rows:
            if row.id in provenance:
                continue
            if before is not None and row.id in before:
                continue
            report("registry-row-without-provenance", row.id)

    if scope == "all":
        if backfill is not None and not backfill.done:
            report("people-backfill-pending", BACKFILL_PENDING_ADDRESS)
        for d, status in decision_statuses(root, folded.decisions, resolver):
            if status == "not_applied":
                report("decision-not-applied", d["decision_id"])
            elif status == "drift":
                report("decision-drift", d["decision_id"])
        for cid in folded.conflicts:
            report("conflicting-decisions", cid)

        live_ids = {row.id for row in rows}
        owner = None
        try:
            from _common import owner_identity
            owner = owner_identity(root)
        except Exception:  # noqa: BLE001 — an unreadable SOUL never blocks the check
            owner = None
        for row in rows:
            if not (root / PROFILE_DIR / f"{row.id}.md").is_file():
                report("profile-missing", row.id)
        profile_dir = root / PROFILE_DIR
        if profile_dir.is_dir():
            for path in profile_dir.glob("*.md"):
                if path.name in _NOT_PROFILE_NAMES or path.name.endswith(".template.md"):
                    continue
                if path.stem not in live_ids and path.stem != owner:
                    report("profile-without-row", path.stem)
        counts = count_mentions(root)
        for row in rows:
            n, last = counts.get(row.id, (0, None))
            if n == 0:
                report("person-without-mentions", row.id)
            if "Mentions" in row.cells or "Last" in row.cells:
                if (row.cells.get("Mentions", "").strip() != str(n)
                        or row.cells.get("Last", "").strip() != (last or "")):
                    report("mentions-stale", row.id)
        if backfill is not None and backfill.registry_converted:
            path = root / REGISTRY_REL
            if path.exists():
                lines = _read_text(path).split("\n")
                for section in LIVE_PERSON_SECTIONS:
                    table = registry_table(lines, section)
                    if table is not None and "Tier" in table.headers:
                        report("tier-column-present", section)

        for cid, occ in by_cid.items():
            if occ.get("captured_by") != "backfill":
                continue
            state = folded.states.get(cid)
            if state is not None and state.state != "OPEN":
                continue
            for rel in occ.get("files") or []:
                text = texts.get(rel) if rel in texts else _safe_text(root, rel)
                if text is None or marker(cid) in text or cid in _safe_items(text, "people_pending"):
                    continue
                labels = {_label_key(m.group(1)) for m in re.finditer(
                    rf"\[\[{_PID_CHARS}\\?\|([^\]\n]+)\]\]", text)}
                if any(_label_key(text[s:e]) in labels
                       for s, e in allowed_name_matches(text, occ["name_display"], names)):
                    report("legacy-ambiguous-span", f"{rel}:{cid}")

        for entry in names.invalid:
            report("variants-entry-invalid", entry)
        for entry in load_policy(root)[1]:
            report("policy-value-invalid", entry)

    return {cls: sorted(addresses) for cls, addresses in sorted(found.items())}
