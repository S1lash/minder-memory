"""What the tables of the contract documents say, held against the programs and skills.

`write-territory.md` says who writes a file, `clarifications.md` which questions exist,
`SOURCES` how a source is routed. A table nobody compares goes wrong in silence: a reader
trusts the row, and the program does something else. Used by `check_registries.py`.

A finding is a string. A `Note` is one too: what the comparison could not work out, or
found and does not refuse. It is printed and turns nothing red.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Set, Tuple

from lib import ownership
from lib.manifest import SKILLS_SOURCE_REL

BASE = "zettelkasten/"
DOCS = BASE + "_system/docs/"
CLARIFICATIONS = DOCS + "clarifications.md"
WRITE_TERRITORY = DOCS + "write-territory.md"
SOURCES = BASE + "_system/registries/SOURCES.template.md"
LIVE_SOURCES = BASE + "_system/registries/SOURCES.md"
PROFILES = BASE + "_system/scripts/metric_day_profiles.py"
RECORDER = "scripts/scheduler/record_tick_telemetry.py"
PROGRAM_DIRS = (BASE + "_system/scripts", "scripts", "scripts/lib", "scripts/scheduler")

_CODE_RE = re.compile(r"`([^`]+)`")
_TYPE_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)+")
_TYPE_LINE_RE = re.compile(r"\*\*Type:\*\*[ \t]*`?([a-z0-9]+(?:-[a-z0-9]+)+)`?[ \t]*$", re.MULTILINE)
_SKILL_RE = re.compile(r"/minder:mem:([a-z:-]*[a-z])")
_PROGRAM_RE = re.compile(r"\b([a-z_][a-z0-9_-]*\.(?:py|sh))\b")
_LOCK_RE = re.compile(r"\.(?:process|maintain|lint|agent-lens|content|roles|resolve)\.lock\b")


class Missing(Exception):
    """A table or file the comparison needs is not there."""


class Note(str):
    """Worth saying, not worth refusing."""


def _text(root: Path, rel: str) -> str:
    try:
        return (root / rel).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise Missing(f"{rel} cannot be read: {exc}") from exc


def _section(root: Path, rel: str, heading: str) -> str:
    text = _text(root, rel)
    found = re.search(rf"^{re.escape(heading)}[ \t]*$(.*?)(?=^#{{1,{heading.count('#')}}} |\Z)", text,
                      re.MULTILINE | re.DOTALL)
    if not found:
        raise Missing(f"{rel} has no `{heading}`")
    return found.group(1)


def _rows(text: str) -> Iterator[Dict[str, str]]:
    header: Optional[List[str]] = None
    for line in text.splitlines():
        if not line.startswith("|"):
            header = None
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        if header is None:
            header = cells
        elif set("".join(cells)) - set("-: "):
            yield dict(zip(header, cells))


def _skill_files(root: Path) -> List[Path]:
    return sorted((root / SKILLS_SOURCE_REL).glob("*/SKILL.md"))


# --- questions ---------------------------------------------------------------------------


class _Names:
    """The string an expression of one module can be, where that can be read off."""

    def __init__(self, path: Path, tree: ast.Module, load) -> None:
        self.tree, self.load = tree, load
        self.constants: Dict[str, ast.expr] = {}
        self.imported: Dict[str, Tuple[str, Optional[str]]] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                for name in node.names:
                    self.imported[name.asname or name.name] = (node.module.split(".")[-1], name.name)
            elif isinstance(node, ast.Import):
                for name in node.names:
                    self.imported[name.asname or name.name] = (name.name.split(".")[-1], None)
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        self.constants[target.id] = node.value

    def of(self, node: ast.AST, within: Optional[ast.AST] = None, depth: int = 0) -> Tuple[Set[str], bool]:
        """(the strings it can be, whether that is all of them)"""
        if depth > 8:
            return set(), False
        again = lambda n: self.of(n, within, depth + 1)     # noqa: E731
        if isinstance(node, ast.Constant):
            return ({node.value}, True) if isinstance(node.value, str) else (set(), False)
        if isinstance(node, ast.IfExp):
            return _joined(again(node.body), again(node.orelse))
        if isinstance(node, ast.JoinedStr):
            texts, whole = {""}, True
            for part in node.values:
                more, known = again(part.value if isinstance(part, ast.FormattedValue) else part)
                whole = whole and known and bool(more)
                texts = {a + b for a in texts for b in more}
            return (texts, True) if whole else (set(), False)
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
            table = self.constants.get(node.value.id)
            if isinstance(table, ast.Dict):
                return _joined(*(again(value) for value in table.values))
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            module = self.imported.get(node.value.id)
            return self._foreign(module[1] or module[0], node.attr, depth) if module else (set(), False)
        if isinstance(node, ast.Name):
            local = [n.value for n in ast.walk(within) if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == node.id for t in n.targets)] if within else []
            if local:
                return _joined(*(again(value) for value in local))
            if node.id in self.constants:
                return self.of(self.constants[node.id], None, depth + 1)
            if node.id in self.imported and self.imported[node.id][1]:
                return self._foreign(*self.imported[node.id], depth)
        return set(), False

    def _foreign(self, module: str, name: str, depth: int) -> Tuple[Set[str], bool]:
        other = self.load(module)
        value = other.constants.get(name) if other else None
        return other.of(value, None, depth + 1) if value is not None else (set(), False)


def _joined(*answers: Tuple[Set[str], bool]) -> Tuple[Set[str], bool]:
    return set().union(*(a for a, _ in answers)), bool(answers) and all(whole for _, whole in answers)


def _raised_by_programs(root: Path) -> Tuple[Dict[str, Set[str]], List[Note]]:
    paths = {p.stem: p for folder in PROGRAM_DIRS for p in sorted((root / folder).glob("*.py"))}
    modules: Dict[str, Optional[_Names]] = {}
    notes: List[Note] = []

    def load(stem: str) -> Optional[_Names]:
        if stem not in modules:
            modules[stem] = None
            if stem in paths:
                try:
                    tree = ast.parse(paths[stem].read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError, SyntaxError) as exc:
                    raise Missing(f"{paths[stem].name} cannot be read: {exc}") from exc
                modules[stem] = _Names(paths[stem], tree, load)
        return modules[stem]

    raised: Dict[str, Set[str]] = {}

    def take(names: _Names, where: str, node: ast.AST, within: Optional[ast.AST]) -> None:
        types, whole = names.of(node, within)
        for name in types:
            raised.setdefault(name, set()).add(where)
        if not whole:
            notes.append(Note(f"{where}:{node.lineno}: which type `{ast.unparse(node)}` is, only a run can tell"))

    for stem in sorted(paths):
        names, where = load(stem), paths[stem].name
        for name in ("AGGREGATES", "SINGLE_FINDINGS"):
            if isinstance(names.constants.get(name), ast.Dict):
                for key in names.constants[name].keys:
                    take(names, where, key, None)
        for name in ("CLUSTER_TYPE", "QUESTION_TYPE"):
            if name in names.constants:
                take(names, where, names.constants[name], None)
        functions = [n for n in ast.walk(names.tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        within = {id(inner): f for f in functions for inner in ast.walk(f)}    # the innermost comes last
        for call in (n for n in ast.walk(names.tree) if isinstance(n, ast.Call)):
            inside = within.get(id(call))
            called = call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", "")
            owner = getattr(getattr(call.func, "value", None), "id", "")
            keywords = {k.arg: k.value for k in call.keywords}
            if called == "finding" and owner == "run" and len(call.args) > 1:
                # One that always names its repair is work for the run, not a question.
                if "repair" not in keywords or isinstance(keywords["repair"], ast.IfExp):
                    take(names, where, call.args[1], inside)
            elif stem.startswith("lint_scans") and "cls" in keywords:
                take(names, where, keywords["cls"], inside)
            elif called == "upsert" and owner == "standing_items" and len(call.args) > 1:
                take(names, where, call.args[1], inside)
            elif called == "update" and owner == "AGGREGATES" and call.args and isinstance(call.args[0], ast.Dict):
                for key in call.args[0].keys:
                    take(names, where, key, None)
    return {name: at for name, at in raised.items() if not name.endswith("-autofix")}, notes


def question_types(root: Path) -> List[str]:
    known = {name for row in _rows(_section(root, CLARIFICATIONS, "## Types"))
             for name in _CODE_RE.findall(row.get("Type", ""))}
    raised, notes = _raised_by_programs(root)
    for path in _skill_files(root):
        for name in _TYPE_LINE_RE.findall(path.read_text(encoding="utf-8")):
            raised.setdefault(name, set()).add(f"{path.parent.name}/SKILL.md")
    return [f"{', '.join(sorted(raised[name]))}: raises `{name}`, which has no row in {CLARIFICATIONS} → Types: a "
            "person could not learn what it means or what ends it" for name in sorted(set(raised) - known)] + notes


# --- who writes what ----------------------------------------------------------------------


class _Writers:
    """Everything a skill or a program can write with: its own text, the programs a skill
    names, and what a program imports."""

    def __init__(self, root: Path) -> None:
        self.programs = {p.name: p for folder in PROGRAM_DIRS for p in (root / folder).glob("*.*")
                         if p.suffix in (".py", ".sh")}
        self.skills = {p.parent.name: p for p in _skill_files(root)}
        self._read: Dict[str, str] = {}

    def path(self, name: str) -> Optional[Path]:
        return self.programs.get(name) or self.skills.get(name)

    def text(self, name: str) -> str:
        if name not in self._read:
            self._read[name] = self.path(name).read_text(encoding="utf-8", errors="replace")
        return self._read[name]

    def _uses(self, name: str) -> Set[str]:
        text = self.text(name)
        if name in self.skills or name.endswith(".sh"):
            used = set(_PROGRAM_RE.findall(text))
        else:
            used = {f"{m}.py" for m in re.findall(r"^\s*(?:from|import)\s+(?:lib\.)?([a-z_0-9]+)", text, re.MULTILINE)}
            used |= {f"{m.strip()}.py" for line in re.findall(r"^\s*from lib import (.+)$", text, re.MULTILINE)
                     for m in re.split(r"[,(]", line.split("#")[0]) if m.strip()}
        # `ownership.py` names every path there is, to say whose it is.
        return {u for u in used if u in self.programs and u not in (name, "ownership.py")}

    def names(self, name: str, wanted: str) -> bool:
        return any(wanted in self.text(text) for text in {name, *self._uses(name)})


def _landmark(path: str) -> str:
    """The last part of a path a text would have to contain: the longest fixed piece of
    its last part that has one."""
    for part in reversed([p for p in path.split("/") if p]):
        fixed = [piece for piece in re.split(r"\{[^}]*\}|[<*][^>/]*>?", part) if len(piece.strip("-._")) > 2]
        if fixed:
            return max(fixed, key=len)
    return path


def write_territory(root: Path) -> List[str]:
    findings: List[str] = []
    writers = _Writers(root)
    for heading, column in (("## Files", "Written by"), ("## Who writes what", "Who")):
        for row in _rows(_section(root, WRITE_TERRITORY, heading)):
            what, who = next(iter(row.values())), row.get(column, "")
            named = [f"minder-mem-{s.replace(':', '-')}" for s in _SKILL_RE.findall(who)]
            named += [c for c in _CODE_RE.findall(who) if _PROGRAM_RE.fullmatch(c)]
            paths = _CODE_RE.findall(what) if column == "Written by" else []
            writes: Dict[str, Set[str]] = {}
            for name in dict.fromkeys(named):
                if writers.path(name) is None:
                    findings.append(f"{WRITE_TERRITORY}: «{what}» names {name} as writer, which does not exist")
                    continue
                writes[name] = {path for path in paths if writers.names(name, _landmark(path))}
                if paths and not writes[name]:
                    findings.append(f"{WRITE_TERRITORY}: `{'`, `'.join(paths)}` is said to be written by {name}, "
                                    "whose text and programs never name it")
            if writes:      # a row of several files may share them out among its writers
                findings += [f"{WRITE_TERRITORY}: `{path}`: none of {', '.join(writes)} names it"
                             for path in paths if all(writes.values()) and not any(path in w for w in writes.values())]
            if "the owner" in who and "(root)" not in what:
                findings += [f"{WRITE_TERRITORY}: `{path}` is said to be the owner's to write, and "
                             "scripts/lib/ownership.py gives it to the engine: an update would undo the edit"
                             for path in paths if ".local." not in path     # an override beside the engine's file
                             and ownership.is_engine_path(BASE + re.sub(r"\{[^}]*\}|\*", "x", path), root)]
    return findings


# --- sources ------------------------------------------------------------------------------


def sources_routing(root: Path) -> List[str]:
    findings: List[str] = []
    skill = _text(root, f"{SKILLS_SOURCE_REL}/minder-mem-process/SKILL.md")
    branches = set(re.findall(r"`Family: ([a-z-]+)`", skill))
    if not branches:
        raise Missing("the process skill names no branch as `Family: …`")
    tree = ast.parse(_text(root, PROFILES))
    profiles = {key.value for node in tree.body if isinstance(node, (ast.Assign, ast.AnnAssign))
                for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
                if getattr(target, "id", "") == "_BY_SOURCE" and isinstance(node.value, ast.Dict)
                for key in node.value.keys if isinstance(key, ast.Constant)}

    def sources(rel: str) -> Dict[str, str]:
        return {row["ID"].strip("`"): row.get("Family", "").strip("` ") or "transcript"
                for heading in ("## Active Sources", "## Reserved Sources")
                for row in _rows(_section(root, rel, heading)) if row.get("ID") and not row["ID"].startswith("_(")}

    shipped = sources(SOURCES)
    offered = {name for row in _rows(_section(root, SOURCES, "### Family routing"))
               for name in _CODE_RE.findall(row.get("Family", ""))}
    for family in sorted(offered | set(shipped.values())):
        if family not in branches:
            findings.append(f"{SOURCES}: family `{family}` has no branch in the process skill (`Family: {family}`)")
    for name, family in sorted(shipped.items()):
        if family == "metric-day" and name not in profiles:
            findings.append(f"{SOURCES}: `{name}` is a metric-day source without a profile in {PROFILES}: its days "
                            "would be read as those of another device")
    if (root / LIVE_SOURCES).is_file():
        for name, family in sorted(sources(LIVE_SOURCES).items()):
            if name not in shipped and (family not in branches or family == "metric-day" and name not in profiles):
                findings.append(Note(f"{LIVE_SOURCES}: the owner's source `{name}` ({family}) is read as "
                                     f"{'a wearable' if family in branches else 'a transcript'}"))
    return findings


# --- telemetry ----------------------------------------------------------------------------


def telemetry_labels(root: Path) -> List[str]:
    """Every id the recorder can give a sub-agent, and every id field, has its place in
    `Telemetry ids`."""
    section = _section(root, WRITE_TERRITORY, "## Telemetry ids")
    rows = list(_rows(section))
    tree = ast.parse(_text(root, RECORDER))
    label = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "label_for_subagent"), None)
    if label is None:
        raise Missing(f"{RECORDER} has no `label_for_subagent`")
    findings = []
    for node in ast.walk(label):
        if isinstance(node, ast.Return) and node.value is not None:
            first = node.value.left if isinstance(node.value, ast.BinOp) else node.value
            if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
                findings.append(Note(f"{RECORDER}:{node.lineno}: which id this returns, only a run can tell"))
            elif first.value not in section:
                findings.append(f"{RECORDER}: writes the id `{first.value}…`, which {WRITE_TERRITORY} → Telemetry ids "
                                "does not name: nobody could resolve it")
    writers = _Writers(root)
    for row in rows:
        field = re.search(r"`([a-z_]+)(?:\[\])?(?:\.([a-z_]+))?`", row.get("Id field", ""))
        if not field:
            continue
        wanted = field.group(2) or field.group(1)
        for name in [f"minder-mem-{s.replace(':', '-')}" for s in _SKILL_RE.findall(row.get("Emitters", ""))] + \
                [p for p in _PROGRAM_RE.findall(row.get("Emitters", "")) if p in writers.programs]:
            if writers.path(name) is None or not writers.names(name, wanted):
                findings.append(f"{WRITE_TERRITORY}: {name} is said to write the id `{wanted}` and never names it")
    return findings


# --- what a skill opens -------------------------------------------------------------------


def skill_loads(root: Path) -> List[str]:
    """No skill loads the index as if it held the rules, or tells the locks apart itself."""
    findings = []
    for path in _skill_files(root):
        text, where = path.read_text(encoding="utf-8"), f"{path.parent.name}/SKILL.md"
        for paragraph in re.split(r"\n\s*\n", text):
            if "SYSTEM_CONFIG" in paragraph and "not there" not in " ".join(paragraph.split()):
                findings.append(f"{where}: opens SYSTEM_CONFIG.md, an index without rules; name the document that "
                                f"holds the rule: «{' '.join(paragraph.split())[:90]}»")
        locks = sorted(set(_LOCK_RE.findall(text)))
        if len(locks) > 2:
            findings.append(f"{where}: lists the locks {', '.join(locks)}; `scripts/lib/locks.py` looks at them, and "
                            "a list in a skill misses the next one")
    return findings
