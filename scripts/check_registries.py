#!/usr/bin/env python3
"""Registry check — every closed vocabulary has one home, and what reads or
writes it agrees with that home.

Failures this prevents, none of which announces itself:

  * **A header that says nothing.** A registry's `registry:` header states what
    one row is, who writes and reads it, how complete it is and what checks it.
    A header missing a key, or with a completeness nobody can test, reads as a
    contract while binding nothing.
  * **A vocabulary restated and drifted.** The concept types live in
    `CONCEPT_TYPES.md`; the manifest schema cannot read a file and the emitter
    keeps a legacy alias map, so both can silently disagree with the registry —
    the emitter writing a type the schema rejects, or an alias landing on a type
    the registry does not emit.
  * **A path the manifest forgot.** A tracked file outside the base that no
    `engine:` / `template:` / `exclude:` entry covers never ships and is nobody's
    — and two entries of different sections covering a path equally are a coin
    toss release would make silently.
  * **Engine spec drifting inside an owner file.** A spec-bearing template's
    declared spec sections must equal its live sibling's; a heading nobody
    classified would be compared by nobody.
  * **A telemetry id that resolves nowhere.** A tick tag a prompt writes that
    the tick guard does not know, a role id the telemetry attributes that no
    role can carry, a source id release would ship without its folders.

Rules (`--rule ID`; all run when none is named):

  registry-headers       every registry of `REQUIRED_REGISTRIES` carries a
                         header (a template row: in the authoring tree only);
                         every `registry:` header in a shipped Markdown or YAML
                         file (and in the manifest) is complete; a declared
                         spec/owner heading exists in its file
  concept-types          `v2.json`'s `concept_type_enum` = the registry's emitted
                         set; every legacy alias lands on an emitted type
  domains                the domains `_common.py` accepts = the table of the
                         thirteen in `DOMAINS.template.md`            (authoring)
  manifest-completeness  every tracked path outside the base classified; no
                         cross-section tie; `seed_skill:` within `engine:`;
                         every `engine:` / `template:` entry exists   (authoring)
  template-live          each spec-bearing row of `REQUIRED_REGISTRIES` is a
                         `template:` entry declaring its spec and owner sections;
                         each spec-bearing template's spec sections equal its
                         live sibling's; every template heading classified once
                                                                       (authoring)
  telemetry-ids          every source id the process pipeline can write under
                         `_sources/processed/` is a SOURCES id; every template
                         source id gets its release folders; tick tags in the
                         prompts = `tick_guard.PROMPTS`; the role-attribution id
                         group = the role id grammar                  (authoring)
  write-territory        a writer named in `write-territory.md` exists and names the
                         path it is said to write; no engine path is the owner's
  registry-completeness  every type of question a program or skill raises has a row
                         in `clarifications.md`
  sources-routing        every family of sources has its branch, every shipped
                         metric-day source its profile               (authoring)
  telemetry-ids-guard    every id the recorder writes is named in `Telemetry ids`
  skill-loads            no skill loads the index `SYSTEM_CONFIG.md` or lists the locks

What a rule could not work out, or saw in the owner's own rows, is printed below its
line and turns nothing red.

Everything checked is read from `--root`. Exit codes (result protocol): 0 every
rule green · 1 a rule is red (it names what it found) · 2 a rule could not run
(the reason on stderr) and none is red. An authoring rule on a released tree,
a rule whose registry is absent, or a file a rule scans that cannot be read or
parsed could not run — never green, never skipped.

Usage:
  python3 scripts/check_registries.py [--root PATH] [--rule ID]
"""

from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import contract_tables  # noqa: E402
from lib import manifest as manifest_lib  # noqa: E402
from lib import spec_sections  # noqa: E402
from lib.portable import configure_std_streams  # noqa: E402

EXIT_GREEN, EXIT_RED, EXIT_COULD_NOT_RUN = 0, 1, 2
GREEN, RED, COULD_NOT_RUN = "green", "red", "could_not_run"

MANIFEST = ".engine-manifest.yml"
BASE_PREFIX = "zettelkasten/"
REQUIRED_HEADER_KEYS = ("identity", "writers", "readers", "completeness", "checked_by")
COMPLETENESS_KINDS = {"closed": (), "open": ("buffer",), "generated": ("by",)}
HEADER_SUFFIXES = (".md", ".yml", ".yaml")

CONCEPT_TYPES_REL = "zettelkasten/_system/registries/CONCEPT_TYPES.md"
COMMON_REL = "zettelkasten/_system/scripts/_common.py"
DOMAINS_TEMPLATE_REL = "zettelkasten/_system/registries/DOMAINS.template.md"
DOMAINS_HEADING = "### The canonical thirteen"
SCHEMA_REL = "zettelkasten/_system/docs/manifest-schema/v2.json"
EMITTER_REL = "zettelkasten/_system/scripts/emit_batch_manifest.py"

TICK_GUARD_REL = ".claude/hooks/tick_guard.py"
PROMPTS_REL = manifest_lib.PROMPTS_SOURCE_REL
PROMPTS_README = "README.md"
TELEMETRY_REL = "scripts/scheduler/record_tick_telemetry.py"
ROLES_CONFIG_REL = "zettelkasten/_system/scripts/roles_config.py"
SOURCES_TEMPLATE_REL = "zettelkasten/_system/registries/SOURCES.template.md"
SOURCE_ID_TABLES = ("active sources", "reserved sources")
SOURCE_REGISTERED_TABLES = SOURCE_ID_TABLES + ("deprecated sources",)
# Where shipped text names a source folder the process pipeline writes under:
# skill bodies and scheduler prompts.
SOURCE_WRITER_DIRS = (manifest_lib.SKILLS_SOURCE_REL, PROMPTS_REL)
SOURCES_PREFIX = BASE_PREFIX + "_sources/"

# The registries a `registry:` header is required on, and whether each carries
# engine spec inside an owner file (spec-bearing: its template must declare
# `spec_sections:` / `owner_sections:`). The one table both `registry-headers`
# and `template-live` read; a registry that gains a header gains its row here.
REQUIRED_REGISTRIES: Tuple[Tuple[str, bool], ...] = (
    (CONCEPT_TYPES_REL, False),
    (MANIFEST, False),
    ("dev/glossary.md", False),
    ("zettelkasten/_system/registries/AUDIENCES.template.md", True),
    (DOMAINS_TEMPLATE_REL, True),
)

_TICK_TAG_RE = re.compile(r"close-tick\.sh\s+(scheduler/[A-Za-z0-9_-]+)")
_ROLE_GROUP_RE = re.compile(r"prompt-\((.*)\)\\\.md")
_SOURCE_FOLDER_RE = re.compile(r"_sources/(?:inbox|processed)/([a-z0-9][a-z0-9-]*)/")
_INBOX_SEGMENT_RE = re.compile(r"_sources/inbox/([^/`\s]+)/")


class CouldNotRun(Exception):
    """The rule cannot look at what it checks; the message says why."""


Finding = str


# --------------------------------------------------------------------------- #
# shared readers
# --------------------------------------------------------------------------- #

def _yaml():
    try:
        import yaml  # noqa: PLC0415
    except ImportError as exc:
        raise CouldNotRun(f"PyYAML is not installed ({exc}) — "
                          "pip install -r zettelkasten/_system/scripts/requirements.txt") from exc
    return yaml


def _load_manifest(root: Path) -> dict:
    path = root / MANIFEST
    if not path.is_file():
        raise CouldNotRun(f"{path} is missing")
    try:
        loaded = _yaml().safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception as exc:  # yaml.YAMLError, OSError, UnicodeDecodeError
        raise CouldNotRun(f"{path} cannot be parsed: {exc}") from exc
    if not isinstance(loaded, dict):
        raise CouldNotRun(f"{path} is not a mapping")
    return loaded


def _require_authoring(root: Path) -> dict:
    manifest = _load_manifest(root)
    if not manifest_lib.is_authoring_tree(root, manifest):
        raise CouldNotRun("not applicable here (authoring only): no strip-seed template source "
                          "is present, so this is a released tree")
    return manifest


def _tracked(root: Path) -> List[str]:
    proc = subprocess.run(["git", "-C", str(root), "-c", "core.quotepath=false", "ls-files", "-z"],
                          capture_output=True)
    if proc.returncode != 0:
        raise CouldNotRun(f"{root} is not a git work tree — tracked paths cannot be listed: "
                          + proc.stderr.decode("utf-8", "replace").strip())
    return [rel for rel in proc.stdout.decode("utf-8").split("\0") if rel]


def _read(root: Path, rel: str, *, what: str) -> str:
    path = root / rel
    if not path.is_file():
        raise CouldNotRun(f"{rel} is missing — the {what} cannot be read")
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise CouldNotRun(f"{rel} cannot be read: {exc}") from exc


def _assigned_literal(root: Path, rel: str, name: str):
    """The literal value assigned to module-level `name` in a Python file."""
    tree = ast.parse(_read(root, rel, what=f"`{name}` source"))
    for node in tree.body:
        targets = (node.targets if isinstance(node, ast.Assign)
                   else [node.target] if isinstance(node, ast.AnnAssign) else [])
        if any(isinstance(t, ast.Name) and t.id == name for t in targets) and node.value:
            try:
                return ast.literal_eval(node.value)
            except ValueError as exc:
                raise CouldNotRun(f"{rel}: `{name}` is not a literal") from exc
    raise CouldNotRun(f"{rel}: no module-level `{name}`")


def _compiled_pattern(root: Path, rel: str, name: str) -> str:
    """The pattern string of `name = re.compile(r"...")` in a Python file."""
    tree = ast.parse(_read(root, rel, what=f"`{name}` source"))
    for node in tree.body:
        if (isinstance(node, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)
                and isinstance(node.value, ast.Call) and node.value.args
                and isinstance(node.value.args[0], ast.Constant)
                and isinstance(node.value.args[0].value, str)):
            return node.value.args[0].value
    raise CouldNotRun(f"{rel}: no `{name} = re.compile(<string>)`")


# --------------------------------------------------------------------------- #
# registry-headers
# --------------------------------------------------------------------------- #

def _header_files(root: Path) -> List[str]:
    """Files whose `registry:` header the rule validates: every shipped
    Markdown / YAML file (engine or template), every such file outside the base
    that the manifest does not exclude, and the manifest itself. Owner data —
    the base's unshipped files — is the owner's, never scanned."""
    manifest = _load_manifest(root)
    try:
        candidates = _tracked(root)
    except CouldNotRun:
        candidates = [p.relative_to(root).as_posix() for p in root.rglob("*")
                      if p.is_file() and ".git" not in p.relative_to(root).parts]
    out = []
    for rel in sorted(set(candidates)):
        if not rel.endswith(HEADER_SUFFIXES) or not (root / rel).is_file():
            continue
        try:
            found = manifest_lib.classify(rel, manifest)
        except manifest_lib.ManifestTieError:
            found = None  # a tie is manifest-completeness' finding; scan the file anyway
        cls = found[0] if found else None
        if cls in ("engine", "template") or rel == MANIFEST:
            out.append(rel)
        elif cls is None and not rel.startswith(BASE_PREFIX):
            out.append(rel)
    return out


def _frontmatter(text: str) -> Optional[str]:
    text = text.replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---\n", 3)
    if end == -1 and text.endswith("\n---"):
        end = len(text) - 4
    return text[4:end] if end != -1 else None


def _has_top_level_registry(text: str) -> bool:
    return re.search(r"(?m)^registry\s*:", text) is not None


def _check_header(rel: str, header, text: str) -> List[Finding]:
    found: List[Finding] = []
    if not isinstance(header, dict):
        return [f"{rel}: `registry:` is not a mapping — it holds {', '.join(REQUIRED_HEADER_KEYS)}"]
    for key in REQUIRED_HEADER_KEYS:
        if key not in header:
            found.append(f"{rel}: registry header lacks `{key}`")
    for key in ("identity", "checked_by"):
        if key in header and not (isinstance(header[key], str) and header[key].strip()):
            found.append(f"{rel}: registry `{key}` must be a non-empty string")
    for key in ("writers", "readers"):
        value = header.get(key)
        if key in header and not (
                (isinstance(value, str) and value.strip())
                or (isinstance(value, list) and value
                    and all(isinstance(v, str) and v.strip() for v in value))):
            found.append(f"{rel}: registry `{key}` must name at least one {key[:-1]}")
    if "completeness" in header:
        found += _check_completeness(rel, header["completeness"])
    has_spec, has_owner = "spec_sections" in header, "owner_sections" in header
    if has_spec != has_owner:
        found.append(f"{rel}: registry declares {'spec_sections' if has_spec else 'owner_sections'} "
                     "without " + ("owner_sections" if has_spec else "spec_sections")
                     + " — every heading must be classified as one or the other")
    if has_spec or has_owner or "prose_sections" in header:
        found += _check_section_lists(rel, header, text)
    return found


def _check_completeness(rel: str, value) -> List[Finding]:
    kinds = " / ".join(f"{{kind: {k}{''.join(', ' + f + ': …' for f in v)}}}"
                       for k, v in COMPLETENESS_KINDS.items())
    if not isinstance(value, dict):
        return [f"{rel}: registry `completeness` is {value!r} — write a mapping: {kinds}"]
    kind = value.get("kind")
    if kind not in COMPLETENESS_KINDS:
        return [f"{rel}: registry `completeness` kind {kind!r} is not one of {kinds}"]
    out = []
    for required in COMPLETENESS_KINDS[kind]:
        if not (isinstance(value.get(required), str) and value[required].strip()):
            out.append(f"{rel}: registry `completeness` kind `{kind}` needs `{required}:`")
    return out


def _check_section_lists(rel: str, header: dict, text: str) -> List[Finding]:
    out: List[Finding] = []
    lists = {}
    for key in ("spec_sections", "owner_sections", "prose_sections"):
        value = header.get(key)
        if value is None:
            continue
        if not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
            out.append(f"{rel}: registry `{key}` must be a list of heading strings")
            continue
        lists[key] = value
    try:
        plain = spec_sections.header_lists(text) or {}
    except spec_sections.SpecSectionError as exc:
        return out + [f"{rel}: {exc}"]
    for key, value in lists.items():
        if plain.get(key) != value:
            out.append(f"{rel}: registry `{key}` reads differently without PyYAML — write each "
                       "heading as a double-quoted item of a block list")
    headings = spec_sections.template_headings(text)
    for key, value in lists.items():
        for heading in value:
            if heading not in headings:
                out.append(f"{rel}: registry `{key}` names {heading!r}, a heading this file "
                           "does not contain")
    both = sorted(set(lists.get("spec_sections", ())) & set(lists.get("owner_sections", ())))
    if both:
        out.append(f"{rel}: heading(s) in both spec_sections and owner_sections: {', '.join(both)}")
    return out


def _required_rows(root: Path, manifest: dict) -> List[str]:
    """The `REQUIRED_REGISTRIES` paths this tree must carry with a header. A row
    that is a `template:` entry counts in the authoring tree only: in a released
    clone release has stripped it to an owner file, seeded long before the
    header existed."""
    if manifest_lib.is_authoring_tree(root, manifest):
        return [rel for rel, _ in REQUIRED_REGISTRIES]
    templates = {str(t) for t in (manifest.get("template") or [])}
    return [rel for rel, _ in REQUIRED_REGISTRIES if rel not in templates]


def _header_data(rel: str, text: str, yaml) -> Optional[dict]:
    """The parsed document holding a top-level `registry:` key, or None when the
    file has no such header. A header that does not parse could not be judged."""
    if rel.endswith(".md"):
        block = _frontmatter(text)
        if block is None or not _has_top_level_registry(block):
            return None
        what = "frontmatter with a `registry:` header"
    else:
        block = text
        if not _has_top_level_registry(block):
            return None
        what = "a YAML file with a `registry:` header"
    try:
        data = yaml.safe_load(block) or {}
    except yaml.YAMLError as exc:
        raise CouldNotRun(f"{rel}: {what} does not parse, so it cannot be checked: {exc}") from exc
    return data if isinstance(data, dict) and "registry" in data else None


def rule_registry_headers(root: Path) -> List[Finding]:
    yaml = _yaml()
    manifest = _load_manifest(root)
    required = _required_rows(root, manifest)
    for rel in required:
        if not (root / rel).is_file():
            raise CouldNotRun(f"{rel} is missing — a registry its header is required on "
                              "(check_registries.REQUIRED_REGISTRIES) cannot be read")
    findings: List[Finding] = []
    for rel in sorted(set(_header_files(root)) | set(required)):
        text = _read(root, rel, what="registry header")
        data = _header_data(rel, text, yaml)
        if data is None:
            if rel in required:
                findings.append(f"{rel}: has no `registry:` header, which it is required to "
                                f"carry — write one with {', '.join(REQUIRED_HEADER_KEYS)}")
            continue
        findings += _check_header(rel, data["registry"], text)
    return findings


# --------------------------------------------------------------------------- #
# concept-types
# --------------------------------------------------------------------------- #

def _root_module(root: Path, rel: str, alias: str):
    path = root / rel
    if not path.is_file():
        raise CouldNotRun(f"{rel} is missing")
    spec = importlib.util.spec_from_file_location(alias, path)
    if spec is None or spec.loader is None:
        raise CouldNotRun(f"{rel} cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[alias] = module
    try:
        spec.loader.exec_module(module)
    except ImportError as exc:
        raise CouldNotRun(f"{rel} cannot be imported: {exc}") from exc
    finally:
        sys.modules.pop(alias, None)
    return module


def rule_concept_types(root: Path) -> List[Finding]:
    registry_text = _read(root, CONCEPT_TYPES_REL, what="concept-type registry")
    common = _root_module(root, COMMON_REL, "_check_registries_common")
    parse = getattr(common, "parse_concept_type_registry", None)
    if parse is None:
        raise CouldNotRun(f"{COMMON_REL} has no `parse_concept_type_registry`")
    try:
        vocabulary = parse(registry_text, root / CONCEPT_TYPES_REL)
    except Exception as exc:  # ConceptTypeRegistryError, from the tree's own module
        raise CouldNotRun(f"{CONCEPT_TYPES_REL}: {exc}") from exc
    emitted = set(vocabulary.emitted)

    findings: List[Finding] = []
    try:
        schema = json.loads(_read(root, SCHEMA_REL, what="manifest schema"))
        enum = schema["$defs"]["concept_type_enum"]["enum"]
    except (ValueError, KeyError, TypeError) as exc:
        raise CouldNotRun(f"{SCHEMA_REL}: no readable `$defs.concept_type_enum.enum` ({exc})") from exc
    duplicates = sorted({value for value in enum if enum.count(value) > 1})
    if duplicates:
        findings.append(f"{SCHEMA_REL}: concept_type_enum repeats {', '.join(duplicates)}")
    missing = sorted(emitted - set(enum))
    if missing:
        findings.append(f"{SCHEMA_REL}: concept_type_enum lacks emitted type(s) {', '.join(missing)} "
                        f"— the registry {CONCEPT_TYPES_REL} marks them emitted")
    extra = sorted(set(enum) - emitted)
    if extra:
        findings.append(f"{SCHEMA_REL}: concept_type_enum carries {', '.join(extra)}, which the "
                        f"registry {CONCEPT_TYPES_REL} does not mark emitted")

    aliases = _assigned_literal(root, EMITTER_REL, "LEGACY_CONCEPT_TYPE_ALIASES")
    if not isinstance(aliases, dict):
        raise CouldNotRun(f"{EMITTER_REL}: LEGACY_CONCEPT_TYPE_ALIASES is not a dict")
    stray = sorted((key, value) for key, value in aliases.items() if value not in emitted)
    for key, value in stray:
        findings.append(f"{EMITTER_REL}: legacy alias {key!r} lands on {value!r}, which is not an "
                        "emitted concept type")
    return findings


# --------------------------------------------------------------------------- #
# domains
# --------------------------------------------------------------------------- #

def rule_domains(root: Path) -> List[Finding]:
    _require_authoring(root)
    text = _read(root, DOMAINS_TEMPLATE_REL, what="domain registry")
    _, found, after = text.partition(DOMAINS_HEADING + "\n")
    if not found:
        raise CouldNotRun(f"{DOMAINS_TEMPLATE_REL} has no heading `{DOMAINS_HEADING}`")
    listed = set(re.findall(r"^\|\s*`([^`]+)`\s*\|", re.split(r"^#{1,3} ", after, maxsplit=1, flags=re.M)[0], re.M))
    accepted = getattr(_root_module(root, COMMON_REL, "_check_registries_common"), "ALLOWED_DOMAINS", None)
    if not accepted:
        raise CouldNotRun(f"{COMMON_REL} has no `ALLOWED_DOMAINS`")
    return ([f"{DOMAINS_TEMPLATE_REL}: lists `{word}`, which {COMMON_REL} does not accept"
             for word in sorted(listed - set(accepted))]
            + [f"{COMMON_REL}: accepts `{word}`, which {DOMAINS_TEMPLATE_REL} does not explain"
               for word in sorted(set(accepted) - listed)])


# --------------------------------------------------------------------------- #
# manifest-completeness
# --------------------------------------------------------------------------- #

def _entry_exists(root: Path, entry: str) -> bool:
    entry = entry.strip()
    if "*" in entry:
        return any(True for _ in root.glob(entry.rstrip("/")))
    path = root / entry.rstrip("/")
    return path.is_dir() if entry.endswith("/") else (path.exists() or path.is_symlink())


def rule_manifest_completeness(root: Path) -> List[Finding]:
    manifest = _require_authoring(root)
    findings: List[Finding] = []
    unclassified: List[str] = []
    for rel in _tracked(root):
        try:
            found = manifest_lib.classify_listed(root, rel, manifest)
        except manifest_lib.ManifestTieError as exc:
            findings.append(f"{MANIFEST}: {exc}")
            continue
        if found is None and not rel.startswith(BASE_PREFIX):
            unclassified.append(rel)
    for rel in unclassified:
        findings.append(f"{rel}: tracked outside the base and covered by no engine:, template: or "
                        f"exclude: entry of {MANIFEST} — declare whether it ships")
    engine = {str(t) for t in (manifest.get("engine") or [])}
    for entry in manifest.get("seed_skill") or []:
        if str(entry) not in engine:
            findings.append(f"{MANIFEST}: seed_skill: entry {entry} is not an engine: entry — "
                            "seed_skill: is an overlay on engine:")
    for section in ("engine", "template"):
        for entry in manifest.get(section) or []:
            if not _entry_exists(root, str(entry)):
                findings.append(f"{MANIFEST}: {section}: entry {entry} does not exist in the tree")
    return findings


# --------------------------------------------------------------------------- #
# template-live
# --------------------------------------------------------------------------- #

def _compare_pair(root: Path, pair: spec_sections.Pair) -> List[Finding]:
    live_rel = pair.live_rel
    try:
        cls = spec_sections.classification(pair.template_text)
    except spec_sections.SpecSectionError as exc:
        return [f"{pair.template_rel}: {exc}"]
    live_path = root / live_rel
    if not live_path.is_file():
        return [f"{live_rel}: missing — the live sibling of {pair.template_rel}"]
    try:
        live_text = live_path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError) as exc:
        return [f"{live_rel}: cannot be read as UTF-8 ({exc})"]
    template = spec_sections.split(pair.template_text.replace("\r\n", "\n"), cls)
    live = spec_sections.split(live_text, cls)
    target_text = {s.name: s.text for s in template if s.kind == "spec"}
    findings: List[Finding] = []
    live_names = [s.name for s in live if s.kind == "spec"]
    enclosing = spec_sections.PREAMBLE
    for segment in live:
        if segment.kind == "owner":
            enclosing = segment.name
            continue
        if segment.kind != "spec":
            continue
        if segment.name not in target_text:
            findings.append(f"{live_rel}: heading {segment.name!r} inside spec section "
                            f"{enclosing!r} is not in {pair.template_rel} — spec sections are "
                            "engine text; owner text belongs under an owner section")
            continue
        enclosing = segment.name
        if segment.text != target_text[segment.name]:
            findings.append(f"{live_rel}: spec section {segment.name!r} differs from "
                            f"{pair.template_rel}")
    for name in target_text:
        if name not in live_names:
            findings.append(f"{live_rel}: spec section {name!r} of {pair.template_rel} is missing")
    owners = [s.name for s in live if s.kind == "owner"]
    for name in cls.owner:
        if owners.count(name) != 1:
            findings.append(f"{live_rel}: owner section {name!r} appears {owners.count(name)} times")
    if not findings and spec_sections.spec_part(live) != spec_sections.spec_part(template):
        findings.append(f"{live_rel}: spec sections are in a different order than in "
                        f"{pair.template_rel}")
    if findings:
        findings.append(f"{live_rel}: reconcile with `python3 scripts/lib/spec_sections.py --apply "
                        f"{live_rel}` (it refuses, naming the remedy, where the live text is the owner's)")
    return findings


def _spec_declaration_findings(root: Path, manifest: dict) -> List[Finding]:
    """Each spec-bearing row of `REQUIRED_REGISTRIES` is a `template:` entry whose
    header declares its spec and owner sections — dropping any of the three
    would otherwise turn the comparison off without a word."""
    templates = {str(t) for t in (manifest.get("template") or [])}
    findings: List[Finding] = []
    for rel, spec_bearing in REQUIRED_REGISTRIES:
        if not spec_bearing:
            continue
        if rel not in templates:
            findings.append(f"{rel}: spec-bearing, but not a template: entry of {MANIFEST} — "
                            "its spec sections would be compared with nothing")
            continue
        text = _read(root, rel, what="spec-bearing template")
        try:
            lists = spec_sections.header_lists(text)
        except spec_sections.SpecSectionError as exc:
            findings.append(f"{rel}: {exc}")
            continue
        if lists is None:
            findings.append(f"{rel}: has no `registry:` header — a spec-bearing template "
                            "declares spec_sections: and owner_sections: in it")
            continue
        for key in ("spec_sections", "owner_sections"):
            if key not in lists:
                findings.append(f"{rel}: its registry header declares no {key}: — a "
                                "spec-bearing template classifies every heading")
    return findings


def rule_template_live(root: Path) -> List[Finding]:
    manifest = _require_authoring(root)
    findings: List[Finding] = _spec_declaration_findings(root, manifest)
    try:
        pairs = spec_sections.find_pairs(root)
    except spec_sections.CannotRun as exc:
        raise CouldNotRun(str(exc)) from exc
    for pair in pairs:
        if pair.prose:
            continue    # the maintainer's own rows; no spec text is authored in that live file
        findings += _compare_pair(root, pair)
    return findings


# --------------------------------------------------------------------------- #
# telemetry-ids
# --------------------------------------------------------------------------- #

def _template_source_rows(text: str, tables: Tuple[str, ...]) -> List[Dict[str, str]]:
    """Every data row of the named sources tables, keyed by header cell,
    placeholder rows aside — read independently of the release parser it is
    checked against."""
    rows: List[Dict[str, str]] = []
    section: Optional[str] = None
    header: Optional[List[str]] = None
    for line in text.splitlines():
        if line.startswith("## "):
            title = line[3:].strip().lower()
            section = title if title.startswith(tables) else None
            header = None
            continue
        if section is None or not line.startswith("|"):
            header = None if not line.startswith("|") else header
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if header is None:
            header = cells
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        cell = cells[0].strip("`").strip()
        if not cell or (cell.startswith("_(") and cell.endswith(")_")):
            continue
        rows.append(dict(zip(header, cells)))
    return rows


def _template_source_ids(text: str) -> List[str]:
    """Every id cell of the Active and Reserved sources tables."""
    return [row[next(iter(row))].strip("`").strip()
            for row in _template_source_rows(text, SOURCE_ID_TABLES)]


def _written_source_ids(root: Path, manifest: dict, sources_text: str) -> Dict[str, List[str]]:
    """Every source id the process pipeline can write under `_sources/processed/`,
    with where each was found. `/minder:mem:process` mirrors `inbox/<id>/` into
    `processed/<id>/` (Step 2.4), so the ids are: the folder segment of every
    Inbox Path cell of the Active and Reserved tables; every literal folder of
    `_sources/inbox/<id>/` or `_sources/processed/<id>/` in a shipped skill body,
    command or scheduler prompt; every engine: / template: entry under those
    folders."""
    found: Dict[str, List[str]] = {}
    for row in _template_source_rows(sources_text, SOURCE_ID_TABLES):
        match = _INBOX_SEGMENT_RE.search(row.get("Inbox Path", ""))
        if match:
            found.setdefault(match.group(1), []).append(
                f"{SOURCES_TEMPLATE_REL} (Inbox Path {match.group(0)})")
    for rel in SOURCE_WRITER_DIRS:
        directory = root / rel
        if not directory.is_dir():
            raise CouldNotRun(f"{rel}/ is missing — the source folders its files name cannot "
                              "be read")
        for path in sorted(directory.rglob("*.md")):
            text = _read(root, path.relative_to(root).as_posix(), what="shipped instruction")
            for source_id in sorted(set(_SOURCE_FOLDER_RE.findall(text))):
                found.setdefault(source_id, []).append(path.relative_to(root).as_posix())
    for section in ("engine", "template"):
        for entry in manifest.get(section) or []:
            entry = str(entry)
            for kind in ("inbox", "processed"):
                prefix = f"{SOURCES_PREFIX}{kind}/"
                if entry.startswith(prefix) and "/" in entry[len(prefix):]:
                    source_id = entry[len(prefix):].split("/", 1)[0]
                    found.setdefault(source_id, []).append(f"{MANIFEST} {section}: {entry}")
    return found


def rule_telemetry_ids(root: Path) -> List[Finding]:
    manifest = _require_authoring(root)
    findings: List[Finding] = []

    # PROCESSED.md: every id the pipeline can write is a registered source id.
    sources_text = _read(root, SOURCES_TEMPLATE_REL, what="SOURCES registry template")
    registered = {row[next(iter(row))].strip("`").strip()
                  for row in _template_source_rows(sources_text, SOURCE_REGISTERED_TABLES)}
    for source_id, places in sorted(_written_source_ids(root, manifest, sources_text).items()):
        if source_id not in registered:
            findings.append(f"{', '.join(places)}: names the source folder {source_id!r}, which "
                            f"no Active, Reserved or Deprecated row of {SOURCES_TEMPLATE_REL} "
                            "registers — PROCESSED.md would record an id the registry does not "
                            "know; register the source or name a registered one")

    # PROCESSED.md: a template source id release cannot give its folders.
    release = _root_module(root, "scripts/release_engine.py", "_check_registries_release")
    parse_ids = getattr(release, "parse_source_ids_from_template", None)
    if parse_ids is None:
        raise CouldNotRun("scripts/release_engine.py has no `parse_source_ids_from_template`")
    released = set(parse_ids(root / SOURCES_TEMPLATE_REL))
    for source_id in _template_source_ids(sources_text):
        if source_id not in released:
            findings.append(f"{SOURCES_TEMPLATE_REL}: source id {source_id!r} is not one release "
                            "creates inbox and processed folders for (an id is "
                            "[a-z0-9][a-z0-9-]*) — the source would ship without its folders")

    # tick-telemetry `tick`: the tags the prompts close with = tick_guard.PROMPTS.
    prompts = _assigned_literal(root, TICK_GUARD_REL, "PROMPTS")
    if not isinstance(prompts, dict):
        raise CouldNotRun(f"{TICK_GUARD_REL}: PROMPTS is not a dict")
    prompt_dir = root / PROMPTS_REL
    if not prompt_dir.is_dir():
        raise CouldNotRun(f"{PROMPTS_REL} is missing")
    named: Dict[str, List[str]] = {}
    for path in sorted(prompt_dir.glob("*.md")):
        if path.name == PROMPTS_README:
            continue
        for tag in set(_TICK_TAG_RE.findall(path.read_text(encoding="utf-8"))):
            named.setdefault(tag, []).append(path.name)
    for tag in sorted(set(prompts) - set(named)):
        findings.append(f"{TICK_GUARD_REL}: PROMPTS registers {tag!r}, which no tick prompt closes "
                        f"with (`close-tick.sh {tag}`)")
    for tag in sorted(set(named) - set(prompts)):
        findings.append(f"{PROMPTS_REL}/{', '.join(named[tag])}: closes with tick tag {tag!r}, "
                        f"which {TICK_GUARD_REL} PROMPTS does not register")
    for tag in sorted(set(named) & set(prompts)):
        if prompts[tag] not in named[tag]:
            findings.append(f"{TICK_GUARD_REL}: PROMPTS maps {tag!r} to {prompts[tag]!r}, but the "
                            f"prompt that closes with it is {', '.join(named[tag])}")

    # tick-telemetry `by_agent[].agent`: the role id group = the role id grammar.
    attribution = _compiled_pattern(root, TELEMETRY_REL, "ROLE_PROMPT_RE")
    grammar = _compiled_pattern(root, ROLES_CONFIG_REL, "_ID_RE")
    group = _ROLE_GROUP_RE.fullmatch(attribution)
    if group is None:
        findings.append(f"{TELEMETRY_REL}: ROLE_PROMPT_RE {attribution!r} is not "
                        "`prompt-(<role id grammar>)\\.md`")
    elif not (grammar.startswith("^") and grammar.endswith("$")):
        findings.append(f"{ROLES_CONFIG_REL}: _ID_RE {grammar!r} is not anchored ^…$")
    elif group.group(1) != grammar[1:-1]:
        findings.append(f"{TELEMETRY_REL}: ROLE_PROMPT_RE's role id group {group.group(1)!r} "
                        f"differs from the role id grammar {grammar[1:-1]!r} in {ROLES_CONFIG_REL} "
                        "— the telemetry would attribute an id no role can carry (or miss one)")
    return findings


# --------------------------------------------------------------------------- #
# driver
# --------------------------------------------------------------------------- #

RULES: Dict[str, Callable[[Path], List[Finding]]] = {
    "registry-headers": rule_registry_headers,
    "concept-types": rule_concept_types,
    "domains": rule_domains,
    "manifest-completeness": rule_manifest_completeness,
    "template-live": rule_template_live,
    "telemetry-ids": rule_telemetry_ids,
    "write-territory": contract_tables.write_territory,
    "registry-completeness": contract_tables.question_types,
    "sources-routing": contract_tables.sources_routing,
    "telemetry-ids-guard": contract_tables.telemetry_labels,
    "skill-loads": contract_tables.skill_loads,
}


def run_rule(rule: str, root: Path) -> Tuple[str, List[str]]:
    try:
        findings = RULES[rule](root)
    except (CouldNotRun, contract_tables.Missing) as exc:
        return COULD_NOT_RUN, [str(exc)]
    red = any(not isinstance(finding, contract_tables.Note) for finding in findings)
    return (RED if red else GREEN), findings


def main(argv: Optional[List[str]] = None) -> int:
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]),
                        help="the tree to check (default: this repository)")
    parser.add_argument("--rule", choices=sorted(RULES), help="run one rule")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()

    red = could_not_run = False
    for rule in ([args.rule] if args.rule else list(RULES)):
        status, lines = run_rule(rule, root)
        if status == GREEN:
            print(f"{rule}: ok")
        elif status == RED:
            red = True
            count = sum(not isinstance(line, contract_tables.Note) for line in lines)
            print(f"{rule}: RED — {count} finding(s)")
        else:
            could_not_run = True
            print(f"{rule}: could not run — {lines[0]}", file=sys.stderr)
            continue
        for line in lines:
            print(f"  {'note: ' if isinstance(line, contract_tables.Note) else ''}{line}")
    if red:
        return EXIT_RED
    return EXIT_COULD_NOT_RUN if could_not_run else EXIT_GREEN


if __name__ == "__main__":
    sys.exit(main())
