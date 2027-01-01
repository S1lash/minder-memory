"""Tests for scripts/check_registries.py — registry headers, concept types,
manifest completeness, template <-> live, telemetry ids (PRE-FLIGHT PR1-D9,
PR1-D10, PR1-D11, PR1-D3 "one-section invariant"; SDD §5.5, §5.9).

Rules and their ids (`--rule ID`):

  registry-headers       every `registry:` header found is complete; a declared
                         spec/owner heading exists in its template
  concept-types          `v2.json`'s `concept_type_enum` = the registry's emitted
                         set; every legacy alias lands on an emitted type
  manifest-completeness  every tracked path outside the base classified; no
                         cross-section tie; `seed_skill:` within `engine:`;
                         every `engine:` / `template:` entry exists
  template-live          the declared spec sections of a template equal its live
                         sibling's (after LF normalisation); every heading of the
                         template classified exactly once
  telemetry-ids          tick tags in the prompts = `tick_guard.PROMPTS`; the
                         role-attribution id group = the role id grammar

Interface pinned here: `python3 scripts/check_registries.py --root PATH
[--rule ID]`; everything checked is read from `--root`; exit 0 green, 1 red,
2 could not run (PR1-D1 result protocol) — including a registry a rule reads
being absent. The authoring-scope rules
(manifest-completeness, template-live, telemetry-ids — PR1-D2) exit 2 on a
released tree. Every refusal test has an accepting sibling.

Fixtures: small synthetic git repositories for the structural rules; for the
rules that read engine code (concept-types, telemetry-ids), a throwaway copy of
this repository's tracked engine files (working-tree bytes) with one defect
planted. The real tree is never written.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from tests import _spec_fixture as fx  # type: ignore

REPO = fx.REPO
CHECK = REPO / "scripts" / "check_registries.py"

AUTHORING_RULES = ("manifest-completeness", "template-live", "telemetry-ids")


def _run(root: Path, rule: str | None = None) -> subprocess.CompletedProcess:
    if not CHECK.is_file():
        pytest.fail("scripts/check_registries.py is missing")
    args = [sys.executable, str(CHECK), "--root", str(root)]
    if rule:
        args += ["--rule", rule]
    return subprocess.run(args, capture_output=True, timeout=600,
                          env={**os.environ, **fx.GIT_ENV})


def _out(proc: subprocess.CompletedProcess) -> str:
    return (proc.stdout + proc.stderr).decode("utf-8", "replace")


def _assert_exit(proc: subprocess.CompletedProcess, code: int) -> str:
    out = _out(proc)
    assert proc.returncode == code, f"expected exit {code}, got {proc.returncode}:\n{out}"
    return out


# --------------------------------------------------------------------------- #
# fixture repositories
# --------------------------------------------------------------------------- #

MD_REGISTRY_REL = "zettelkasten/_system/registries/WIDGETS.md"
YAML_REGISTRY_REL = "zettelkasten/_system/registries/widgets.yml"
REQUIRED_KEYS = ("identity", "writers", "readers", "completeness", "checked_by")


COMPLETENESS = {
    "closed": "\n    kind: closed",
    "open": "\n    kind: open\n    buffer: zettelkasten/_system/state/widget-candidates.jsonl",
    "generated": "\n    kind: generated\n    by: zettelkasten/_system/scripts/render_widgets.py",
}


def _registry_block(*, drop: str | None = None, completeness: str = COMPLETENESS["closed"],
                    indent: str = "") -> str:
    """`completeness` is the raw YAML after `completeness:` — a mapping with a
    `kind` (`closed` / `open` + `buffer` / `generated` + `by`)."""
    values = {
        "identity": "the widget id a row declares",
        "writers": "\n" + indent + "    - /minder:mem:process",
        "readers": "\n" + indent + "    - zettelkasten/_system/scripts/_common.py",
        "completeness": completeness,
        "checked_by": "check_registries",
    }
    lines = [indent + "registry:"]
    for key in REQUIRED_KEYS:
        if key == drop:
            continue
        value = values[key]
        sep = "" if value.startswith("\n") else " "
        lines.append(f"{indent}  {key}:{sep}{value}")
    return "\n".join(lines) + "\n"


def _md_registry(**kw) -> str:
    # `title:` beside `registry:` — a header sits next to frontmatter the file
    # already has (SDD §5.5), which is the unusual-but-valid shape.
    return ("---\ntitle: Widgets\nlast_updated: 2026-05-02\n" + _registry_block(**kw)
            + "---\n\n# Widgets\n\n| ID | Meaning |\n|---|---|\n| `w1` | one |\n")


def _yaml_registry(**kw) -> str:
    return "version: 1\n" + _registry_block(**kw) + "\nwidgets:\n  - w1\n"


CONCEPT_TYPES_REL = "zettelkasten/_system/registries/CONCEPT_TYPES.md"
GLOSSARY_REL = "dev/glossary.md"
# The registries PR 1 requires a header on (review-fix round A): two engine
# files, the manifest, and the two spec-bearing templates. Later PRs add rows.
REQUIRED_MD_ENGINE = (CONCEPT_TYPES_REL, GLOSSARY_REL)
SPEC_TEMPLATES = (fx.TEMPLATE_REL, fx.SECOND_TEMPLATE_REL)
REQUIRED = REQUIRED_MD_ENGINE + (".engine-manifest.yml",) + SPEC_TEMPLATES


def _headed(title: str) -> str:
    """An engine registry carrying a complete header."""
    return "---\n" + _registry_block() + "---\n\n# " + title + "\n\n| ID | Meaning |\n|---|---|\n"


def _structural_repo(root: Path, files: dict, *, manifest: str | None = None,
                     commit: bool = True) -> Path:
    """A small authoring tree: a manifest that classifies every tracked path
    outside the base, both spec-bearing pairs, every registry PR 1 requires a
    header on (headed), `scripts/`, an owner note."""
    fx.init_repo(root)
    base_files = {
        ".engine-manifest.yml": manifest if manifest is not None else fx.manifest_text(
            engine=(".engine-manifest.yml", "scripts/", "dev/", CONCEPT_TYPES_REL,
                    "zettelkasten/_system/registries/WIDGETS.md",
                    "zettelkasten/_system/registries/widgets.yml"),
            templates=SPEC_TEMPLATES,
            exclude=("zettelkasten/_system/state/",)),
        "scripts/tool.py": "print('tool')\n",
        CONCEPT_TYPES_REL: _headed("Concept Types"),
        GLOSSARY_REL: _headed("Glossary"),
        fx.TEMPLATE_REL: fx.template_text(fx.V1),
        fx.LIVE_REL: fx.live_text(fx.V1),
        fx.SECOND_TEMPLATE_REL: fx.template_text(fx.V1),
        fx.SECOND_LIVE_REL: fx.live_text(fx.V1),
        "zettelkasten/1_projects/моя-заметка.md": "# Owner note\n",
    }
    base_files.update(files)
    for rel, data in base_files.items():
        if data is not None:
            fx.write(root, rel, data)
    if commit:
        fx.commit_all(root, "fixture")
    return root


# --------------------------------------------------------------------------- #
# registry-headers
# --------------------------------------------------------------------------- #

class TestRegistryHeaders:
    RULE = "registry-headers"

    def test_complete_markdown_and_yaml_headers_are_green(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {
            MD_REGISTRY_REL: _md_registry(), YAML_REGISTRY_REL: _yaml_registry()})
        _assert_exit(_run(root, self.RULE), 0)

    @pytest.mark.parametrize("key", REQUIRED_KEYS)
    def test_markdown_header_missing_a_key_is_red(self, tmp_path, key):
        root = _structural_repo(tmp_path / "r", {MD_REGISTRY_REL: _md_registry(drop=key)})
        out = _assert_exit(_run(root, self.RULE), 1)
        assert "WIDGETS.md" in out and key in out

    @pytest.mark.parametrize("key", REQUIRED_KEYS)
    def test_yaml_header_missing_a_key_is_red(self, tmp_path, key):
        root = _structural_repo(tmp_path / "r", {YAML_REGISTRY_REL: _yaml_registry(drop=key)})
        out = _assert_exit(_run(root, self.RULE), 1)
        assert "widgets.yml" in out and key in out

    @pytest.mark.parametrize("raw", [
        "closed",                                   # a bare string, not the mapping
        "\n    kind: mostly",                       # an unknown kind
        "\n    kind: open",                         # open without its buffer
        "\n    kind: generated",                    # generated without its writer
        "\n    buffer: x.jsonl",                    # no kind at all
    ])
    def test_malformed_completeness_is_red(self, tmp_path, raw):
        root = _structural_repo(tmp_path / "r", {MD_REGISTRY_REL: _md_registry(completeness=raw)})
        out = _assert_exit(_run(root, self.RULE), 1)
        assert "completeness" in out

    @pytest.mark.parametrize("kind", sorted(COMPLETENESS))
    def test_each_completeness_kind_is_green(self, tmp_path, kind):
        root = _structural_repo(tmp_path / "r", {
            MD_REGISTRY_REL: _md_registry(completeness=COMPLETENESS[kind]),
            YAML_REGISTRY_REL: _yaml_registry(completeness=COMPLETENESS[kind])})
        _assert_exit(_run(root, self.RULE), 0)

    def test_flow_style_completeness_is_green(self, tmp_path):
        """SIBLING: `{kind: closed}` is the same mapping written inline."""
        root = _structural_repo(tmp_path / "r", {
            MD_REGISTRY_REL: _md_registry(completeness="{kind: closed}")})
        _assert_exit(_run(root, self.RULE), 0)

    def test_listed_heading_absent_from_its_template_is_red(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {
            fx.TEMPLATE_REL: fx.header(spec=fx.SPEC_HEADINGS + ("## Ghost",)) + fx.body(**fx.V1)})
        out = _assert_exit(_run(root, self.RULE), 1)
        assert "## Ghost" in out

    def test_spec_sections_without_owner_sections_is_red(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {
            fx.TEMPLATE_REL: fx.header(owner=None) + fx.body(**fx.V1)})
        out = _assert_exit(_run(root, self.RULE), 1)
        assert "owner_sections" in out

    def test_registry_word_outside_frontmatter_is_not_a_header(self, tmp_path):
        """SIBLING: only frontmatter (Markdown) or a top-level mapping (YAML) is a
        header; a body line and a JSON key are not."""
        root = _structural_repo(tmp_path / "r", {
            "zettelkasten/_system/registries/PROSE.md": "# Prose\n\nregistry: a word in a body\n",
            "zettelkasten/_system/registries/data.json": json.dumps({"registry": {}}) + "\n",
        })
        _assert_exit(_run(root, self.RULE), 0)

    def test_real_tree_is_green(self):
        _assert_exit(_run(REPO, self.RULE), 0)


def _frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{path} has no frontmatter"
    return yaml.safe_load(text.split("\n---\n", 1)[0][4:]) or {}


def _sections(path: Path) -> list[str]:
    """`_preamble` (everything before the first `##`) plus every later heading."""
    out, fence, seen_h2 = ["_preamble"], False, False
    text = path.read_text(encoding="utf-8")
    body = text.split("\n---\n", 1)[1] if text.startswith("---\n") else text
    for line in body.splitlines():
        if line.startswith(("```", "~~~")):
            fence = not fence
            continue
        if fence:
            continue
        if re.match(r"^#{2,6} ", line):
            seen_h2 = True
        if seen_h2 and re.match(r"^#{1,6} ", line):
            out.append(line.rstrip())
    return out


class TestPr1Headers:
    """The headers PR 1 writes (PR1-D9): concept types, the manifest, and the
    AUDIENCES / DOMAINS templates. `dev/glossary.md` lands with G5."""

    @pytest.mark.parametrize("rel", [
        "zettelkasten/_system/registries/CONCEPT_TYPES.md",
        "zettelkasten/_system/registries/AUDIENCES.template.md",
        "zettelkasten/_system/registries/DOMAINS.template.md",
    ])
    def test_markdown_registry_carries_a_complete_header(self, rel):
        header = _frontmatter(REPO / rel).get("registry")
        assert isinstance(header, dict), f"{rel}: no `registry:` header"
        missing = [k for k in REQUIRED_KEYS if k not in header]
        assert not missing, f"{rel}: header lacks {missing}"
        assert header["completeness"] == {"kind": "closed"}, header["completeness"]

    def test_manifest_carries_a_complete_header(self):
        header = yaml.safe_load((REPO / ".engine-manifest.yml").read_text(encoding="utf-8"))["registry"]
        assert [k for k in REQUIRED_KEYS if k not in header] == []
        assert header["completeness"] == {"kind": "closed"}, header["completeness"]

    @pytest.mark.parametrize("name", ["AUDIENCES", "DOMAINS"])
    def test_spec_bearing_template_classifies_every_heading(self, name):
        """Every section but `## Extensions` is spec — `_preamble` included;
        `## Extensions` is owner."""
        path = REPO / f"zettelkasten/_system/registries/{name}.template.md"
        header = _frontmatter(path)["registry"]
        headings = _sections(path)
        assert header.get("owner_sections") == ["## Extensions"]
        assert sorted(header.get("spec_sections") or []) == sorted(
            h for h in headings if h != "## Extensions")

    @pytest.mark.parametrize("name", ["TAGS"])
    def test_tags_template_declares_no_spec_sections(self, name):
        path = REPO / f"zettelkasten/_system/registries/{name}.template.md"
        text = path.read_text(encoding="utf-8")
        assert "spec_sections" not in text


# --------------------------------------------------------------------------- #
# manifest-completeness
# --------------------------------------------------------------------------- #

def _manifest(**kw) -> str:
    """The manifest classifies itself and `dev/`, as the real one does."""
    kw["engine"] = (".engine-manifest.yml", "dev/") + tuple(kw.get("engine", ("scripts/",)))
    kw.setdefault("templates", SPEC_TEMPLATES)
    kw.setdefault("exclude", ("zettelkasten/_system/state/",))
    return fx.manifest_text(**kw)


class TestManifestCompleteness:
    RULE = "manifest-completeness"

    def test_classified_tree_is_green(self, tmp_path):
        """Owner files inside the base need no entry."""
        root = _structural_repo(tmp_path / "r", {}, manifest=_manifest())
        _assert_exit(_run(root, self.RULE), 0)

    def test_tracked_unclassified_path_outside_the_base_is_red(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {"stray.txt": "x\n"}, manifest=_manifest())
        out = _assert_exit(_run(root, self.RULE), 1)
        assert "stray.txt" in out

    def test_untracked_file_is_not_considered(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {}, manifest=_manifest())
        fx.write(root, "stray.txt", "x\n")
        _assert_exit(_run(root, self.RULE), 0)

    def test_cyrillic_unclassified_path_is_reported_verbatim(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {"заметка.md": "x\n"}, manifest=_manifest())
        out = _assert_exit(_run(root, self.RULE), 1)
        assert "заметка.md" in out

    def test_equal_specificity_cross_section_tie_is_red(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {"docs/a.md": "x\n"},
                                manifest=_manifest(engine=("scripts/", "docs/"),
                                                   exclude=("zettelkasten/_system/state/", "docs/")))
        out = _assert_exit(_run(root, self.RULE), 1)
        assert "docs/" in out

    def test_more_specific_entry_inside_an_excluded_dir_is_green(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {"docs/a.md": "x\n", "docs/b.md": "y\n"},
                                manifest=_manifest(engine=("scripts/", "docs/a.md"),
                                                   exclude=("zettelkasten/_system/state/", "docs/")))
        _assert_exit(_run(root, self.RULE), 0)

    def test_seed_skill_outside_engine_is_red(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {}, manifest=_manifest(
            seed_skill=("integrations/claude-code/skills/x/STATE.template.md",)))
        out = _assert_exit(_run(root, self.RULE), 1)
        assert "STATE.template.md" in out

    def test_seed_skill_within_engine_is_green(self, tmp_path):
        skill_seed = "docs/STATE.template.md"
        root = _structural_repo(tmp_path / "r", {skill_seed: "seed\n"}, manifest=_manifest(
            engine=("scripts/", skill_seed), seed_skill=(skill_seed,)))
        _assert_exit(_run(root, self.RULE), 0)

    def test_a_link_to_a_listed_folder_is_green_and_to_another_red(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {"docs/a.md": "x\n"}, manifest=_manifest(
            engine=("scripts/", "docs/", "links/one/")))
        (root / "links").mkdir()
        for name in ("one", "two"):
            (root / "links" / name).symlink_to("../docs")
        fx.commit_all(root, "links")
        out = _assert_exit(_run(root, self.RULE), 1)
        assert "links/two" in out and "links/one:" not in out

    def test_absent_engine_entry_is_red(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {}, manifest=_manifest(
            engine=("scripts/", "docs/gone.md")))
        out = _assert_exit(_run(root, self.RULE), 1)
        assert "docs/gone.md" in out

    def test_absent_template_entry_is_red(self, tmp_path):
        gone = "zettelkasten/_system/registries/GONE.template.md"
        root = _structural_repo(tmp_path / "r", {}, manifest=_manifest(
            templates=(fx.TEMPLATE_REL, gone)))
        out = _assert_exit(_run(root, self.RULE), 1)
        assert "GONE.template.md" in out

    def test_absent_exclude_entry_is_green(self, tmp_path):
        """`exclude:` declares what never ships when present."""
        root = _structural_repo(tmp_path / "r", {}, manifest=_manifest(
            exclude=("zettelkasten/_system/state/", "shipped-quote-exceptions.txt")))
        _assert_exit(_run(root, self.RULE), 0)

    def test_missing_manifest_cannot_run(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {".engine-manifest.yml": None})
        assert not (root / ".engine-manifest.yml").exists()
        out = _assert_exit(_run(root, self.RULE), 2)
        assert out.strip(), "could-not-run carries a reason"

    def test_real_tree_is_green(self):
        _assert_exit(_run(REPO, self.RULE), 0)


# --------------------------------------------------------------------------- #
# template-live
# --------------------------------------------------------------------------- #

class TestTemplateLive:
    RULE = "template-live"

    def _repo(self, tmp_path, live, template=None) -> Path:
        files = {fx.LIVE_REL: live}
        if template is not None:
            files[fx.TEMPLATE_REL] = template
        return _structural_repo(tmp_path / "r", files)

    def test_equal_spec_sections_are_green(self, tmp_path):
        root = self._repo(tmp_path, fx.live_text(fx.V1))
        _assert_exit(_run(root, self.RULE), 0)

    def test_spec_drift_is_red(self, tmp_path):
        root = self._repo(tmp_path, fx.live_text(fx.V2))
        out = _assert_exit(_run(root, self.RULE), 1)
        assert "AUDIENCES.md" in out and "## Semantics" in out

    def test_preamble_drift_is_red(self, tmp_path):
        """The title prose before the first `##` is the spec section `_preamble`."""
        root = self._repo(tmp_path, fx.live_text(fx.V1).replace(
            "Whitelist of audience tags.", "Whitelist of my own tags."))
        out = _assert_exit(_run(root, self.RULE), 1)
        assert fx.PREAMBLE in out

    def test_owner_drift_is_green(self, tmp_path):
        """Owner rows, an owner sub-heading inside `## Extensions`, and a
        different frontmatter are not compared."""
        owned = fx.EXTENSIONS_OWNED.replace("book-club", "chess-club") + "#### Ещё\n\nmore\n\n"
        live = "---\nlast_updated: 2027-01-01\nmine: true\n---\n" + fx.body(extensions=owned, **fx.V1)
        root = self._repo(tmp_path, live)
        _assert_exit(_run(root, self.RULE), 0)

    def test_crlf_live_file_is_green(self, tmp_path):
        root = self._repo(tmp_path, fx.to_crlf(fx.live_text(fx.V1)))
        _assert_exit(_run(root, self.RULE), 0)

    def test_unclassified_template_heading_is_red(self, tmp_path):
        spec = tuple(h for h in fx.SPEC_HEADINGS if h != "### Canonical")
        root = self._repo(tmp_path, fx.live_text(fx.V1),
                          template=fx.header(spec=spec) + fx.body(**fx.V1))
        out = _assert_exit(_run(root, self.RULE), 1)
        assert "### Canonical" in out

    def test_owner_heading_inside_a_spec_section_is_red(self, tmp_path):
        live = fx.live_text(fx.V1).replace(
            "Rows are pipe tables.\n", "Rows are pipe tables.\n\n### My aside\n\nmine\n")
        root = self._repo(tmp_path, live)
        out = _assert_exit(_run(root, self.RULE), 1)
        assert "## Format" in out

    def test_missing_spec_heading_in_live_is_red(self, tmp_path):
        live = fx.live_text(fx.V1).replace("## Examples\n", "")
        root = self._repo(tmp_path, live)
        out = _assert_exit(_run(root, self.RULE), 1)
        assert "## Examples" in out

    def test_template_without_spec_sections_is_never_compared(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {
            fx.PLAIN_TEMPLATE_REL: fx.PLAIN_TEMPLATE,
            fx.PLAIN_LIVE_REL: "# Tag Registry\n\nThe owner rewrote all of it.\n",
        }, manifest=fx.manifest_text(templates=SPEC_TEMPLATES + (fx.PLAIN_TEMPLATE_REL,),
                                     engine=(".engine-manifest.yml", "scripts/", "dev/"),
                                     exclude=("zettelkasten/_system/state/",)))
        _assert_exit(_run(root, self.RULE), 0)

    def test_real_tree_is_green(self):
        _assert_exit(_run(REPO, self.RULE), 0)


# --------------------------------------------------------------------------- #
# authoring scope on a released tree
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("rule", AUTHORING_RULES)
def test_authoring_rule_on_a_released_tree_cannot_run(tmp_path, rule):
    """PR1-D2: no strip-seed template source present -> exit 2, never 1."""
    root = fx.released_clone(tmp_path / "clone")
    out = _assert_exit(_run(root, rule), 2)
    assert out.strip()


# --------------------------------------------------------------------------- #
# engine copies — concept-types and telemetry-ids read engine code
# --------------------------------------------------------------------------- #

_COPY_EXCLUDED = ("platform/", "zettelkasten/_system/state/", "zettelkasten/_system/views/")


def _wanted(rel: str) -> bool:
    if rel.startswith(_COPY_EXCLUDED):
        return rel.startswith("zettelkasten/_system/views/") and ".template." in rel
    if rel.startswith("zettelkasten/"):
        return rel.startswith("zettelkasten/_system/") or (
            rel.startswith("zettelkasten/5_meta/") and rel.count("/") == 2)
    return True


@pytest.fixture(scope="module")
def pristine_copy(tmp_path_factory) -> Path:
    """The tracked engine files (working-tree bytes) as a committed git repo."""
    root = tmp_path_factory.mktemp("engine-copy") / "repo"
    listed = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z"],
                            capture_output=True, check=True).stdout.decode("utf-8")
    fx.init_repo(root)
    for rel in filter(None, listed.split("\0")):
        src = REPO / rel
        if not _wanted(rel) or src.is_symlink() or not src.is_file():
            continue
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
    fx.commit_all(root, "engine copy")
    return root


@pytest.fixture
def engine_copy(pristine_copy, tmp_path) -> Path:
    dest = tmp_path / "copy"
    shutil.copytree(pristine_copy, dest, symlinks=True)
    return dest


def _edit_enum(root: Path, mutate) -> None:
    """Edit `concept_type_enum` in the copy's v2.json at the JSON level."""
    path = root / V2_JSON
    schema = json.loads(path.read_text(encoding="utf-8"))
    enum = schema["$defs"]["concept_type_enum"]["enum"]
    mutate(enum)
    path.write_bytes((json.dumps(schema, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    fx.commit_all(root, "plant: v2.json enum")


def _edit(root: Path, rel: str, old: str, new: str, count: int = 1) -> None:
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert text.count(old) >= 1, f"{rel}: fixture anchor {old!r} not found"
    path.write_bytes(text.replace(old, new, count).encode("utf-8"))
    fx.commit_all(root, f"plant: {rel}")


V2_JSON = "zettelkasten/_system/docs/manifest-schema/v2.json"
EMITTER = "zettelkasten/_system/scripts/emit_batch_manifest.py"
CONCEPT_TYPES = "zettelkasten/_system/registries/CONCEPT_TYPES.md"
TICK_GUARD = ".claude/hooks/tick_guard.py"
PROMPTS_DIR = "integrations/scheduler"
TELEMETRY = "scripts/scheduler/record_tick_telemetry.py"
ROLES_CONFIG = "zettelkasten/_system/scripts/roles_config.py"
SOURCES_TEMPLATE = "zettelkasten/_system/registries/SOURCES.template.md"


class TestConceptTypes:
    RULE = "concept-types"

    def test_missing_registry_cannot_run(self, engine_copy):
        (engine_copy / CONCEPT_TYPES).unlink()
        fx.commit_all(engine_copy, "plant: no concept-type registry")
        out = _assert_exit(_run(engine_copy, self.RULE), 2)
        assert "CONCEPT_TYPES.md" in out

    def test_real_tree_is_green(self):
        _assert_exit(_run(REPO, self.RULE), 0)

    def test_unmodified_copy_is_green(self, engine_copy):
        _assert_exit(_run(engine_copy, self.RULE), 0)

    def test_schema_enum_missing_an_emitted_type_is_red(self, engine_copy):
        _edit_enum(engine_copy, lambda enum: enum.remove("technical"))
        out = _assert_exit(_run(engine_copy, self.RULE), 1)
        assert "technical" in out

    def test_schema_enum_carrying_a_non_emitted_type_is_red(self, engine_copy):
        _edit_enum(engine_copy, lambda enum: enum.append("person"))
        out = _assert_exit(_run(engine_copy, self.RULE), 1)
        assert "person" in out

    def test_alias_onto_a_non_emitted_type_is_red(self, engine_copy):
        _edit(engine_copy, EMITTER, '"tech": "technical",', '"tech": "project",')
        out = _assert_exit(_run(engine_copy, self.RULE), 1)
        assert "tech" in out

    def test_registry_is_the_home_of_the_emitted_set(self, engine_copy):
        """Flip `technical` to not-emitted in the registry: the schema enum and
        every alias onto it no longer agree with the vocabulary's home."""
        path = engine_copy / CONCEPT_TYPES
        lines = path.read_text(encoding="utf-8").split("\n")
        hits = [i for i, line in enumerate(lines) if line.startswith("| `technical`")]
        assert len(hits) == 1, "the registry has exactly one `technical` row"
        cells = lines[hits[0]].split("|")
        flipped = [" no " if c.strip().lower() == "yes" else c for c in cells]
        assert flipped != cells, "the `technical` row carries an Emitted cell `yes`"
        lines[hits[0]] = "|".join(flipped)
        path.write_bytes("\n".join(lines).encode("utf-8"))
        fx.commit_all(engine_copy, "plant: technical not emitted")
        out = _assert_exit(_run(engine_copy, self.RULE), 1)
        assert "technical" in out


class TestTelemetryIds:
    RULE = "telemetry-ids"

    def test_missing_sources_registry_cannot_run(self, engine_copy):
        (engine_copy / SOURCES_TEMPLATE).unlink()
        fx.commit_all(engine_copy, "plant: no sources registry")
        out = _assert_exit(_run(engine_copy, self.RULE), 2)
        assert "SOURCES" in out

    def test_source_id_release_cannot_give_folders_is_red(self, engine_copy):
        """PROCESSED.md's id is the `_sources/processed/<id>/` segment, and a
        release creates those folders only for ids
        `release_engine.parse_source_ids_from_template` yields. A row whose id
        it drops would ship with no inbox and no processed folder."""
        text = (engine_copy / SOURCES_TEMPLATE).read_text(encoding="utf-8")
        row = next(line for line in text.splitlines() if line.startswith("| notes |"))
        _edit(engine_copy, SOURCES_TEMPLATE, row,
              row + "\n" + row.replace("| notes |", "| My_Source |", 1))
        out = _assert_exit(_run(engine_copy, self.RULE), 1)
        assert "My_Source" in out

    def test_real_tree_is_green(self):
        _assert_exit(_run(REPO, self.RULE), 0)

    def test_unmodified_copy_is_green(self, engine_copy):
        """The README table names every tag too; only the prompt files count. The
        sources template's `_(empty)_` placeholder row is not an id."""
        _assert_exit(_run(engine_copy, self.RULE), 0)

    def test_registered_tag_no_prompt_names_is_red(self, engine_copy):
        _edit(engine_copy, TICK_GUARD, '"scheduler/content": "content-tick.md",',
              '"scheduler/content": "content-tick.md",\n    "scheduler/ghost": "ghost.md",')
        out = _assert_exit(_run(engine_copy, self.RULE), 1)
        assert "scheduler/ghost" in out

    def test_prompt_tag_missing_from_prompts_is_red(self, engine_copy):
        _edit(engine_copy, f"{PROMPTS_DIR}/lint-nightly.md",
              "close-tick.sh scheduler/lint`", "close-tick.sh scheduler/lint-nightly`")
        out = _assert_exit(_run(engine_copy, self.RULE), 1)
        assert "scheduler/lint" in out

    def test_tag_mapped_to_the_wrong_prompt_file_is_red(self, engine_copy):
        _edit(engine_copy, TICK_GUARD, '"scheduler/lint": "lint-nightly.md",',
              '"scheduler/lint": "content-tick.md",')
        out = _assert_exit(_run(engine_copy, self.RULE), 1)
        assert "scheduler/lint" in out

    def test_role_attribution_wider_than_the_role_grammar_is_red(self, engine_copy):
        text = (engine_copy / TELEMETRY).read_text(encoding="utf-8")
        match = re.search(r'ROLE_PROMPT_RE = re\.compile\(r"prompt-\((.*?)\)\\\.md"\)', text)
        assert match, "ROLE_PROMPT_RE keeps the shape prompt-(<id>)\\.md"
        _edit(engine_copy, TELEMETRY, match.group(0),
              'ROLE_PROMPT_RE = re.compile(r"prompt-([A-Za-z0-9][A-Za-z0-9._-]*)\\.md")')
        out = _assert_exit(_run(engine_copy, self.RULE), 1)
        assert "ROLE_PROMPT_RE" in out or "role" in out.lower()

    def test_role_grammar_changed_alone_is_red(self, engine_copy):
        text = (engine_copy / ROLES_CONFIG).read_text(encoding="utf-8")
        match = re.search(r'^_ID_RE = re\.compile\(r"[^"]*"\)', text, re.MULTILINE)
        assert match, "roles_config keeps its `_ID_RE` grammar"
        _edit(engine_copy, ROLES_CONFIG, match.group(0),
              '_ID_RE = re.compile(r"^[a-z0-9_][a-z0-9_-]*$")')
        _assert_exit(_run(engine_copy, self.RULE), 1)


# --------------------------------------------------------------------------- #
# the contract documents the pair table and the writer live in
# --------------------------------------------------------------------------- #

WRITE_TERRITORY = REPO / "zettelkasten/_system/docs/write-territory.md"


def _section(text: str, heading: str) -> str:
    """From `heading` to the next heading of the same or a higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    lines = text.split("\n")
    start = lines.index(heading)
    out = []
    for line in lines[start + 1:]:
        m = re.match(r"^(#{1,6}) ", line)
        if m and len(m.group(1)) <= level:
            break
        out.append(line)
    return "\n".join(out)


class TestContractDocuments:
    def test_the_table_of_files_lists_the_id_bearing_logs(self):
        index = _section(WRITE_TERRITORY.read_text(encoding="utf-8"), "## Files")
        for name in ("agent-lens-runs.jsonl", "PROCESSED.md", "BATCH_LOG.md", "state/batches/"):
            rows = [ln for ln in index.split("\n") if ln.startswith("|") and name in ln]
            assert rows, f"the table of files has no row for {name}"

    def test_telemetry_ids_table_lives_beside_the_table_of_files(self):
        table = _section(WRITE_TERRITORY.read_text(encoding="utf-8"), "## Telemetry ids")
        header = next(ln for ln in table.split("\n") if ln.startswith("|"))
        cells = [c.strip() for c in header.strip().strip("|").split("|")]
        assert cells == ["Log", "Id field", "Emitters", "Resolves in", "Registry side"]
        for log in ("tick-telemetry.jsonl", "agent-lens-runs.jsonl", "PROCESSED.md",
                    "state/batches/", "BATCH_LOG.md"):
            assert any(log in ln for ln in table.split("\n") if ln.startswith("|")), log

    def test_write_territory_names_the_spec_section_writer(self):
        territory = _section(WRITE_TERRITORY.read_text(encoding="utf-8"), "## Files")
        rows = [ln for ln in territory.split("\n")
                if ln.startswith("|") and "spec_sections.py" in ln]
        assert rows, "no row of «Files» names scripts/lib/spec_sections.py"
        assert any("AUDIENCES.md" in r and "DOMAINS.md" in r for r in rows)

    @pytest.mark.parametrize("name", ["AUDIENCES.md", "DOMAINS.md"])
    def test_the_table_of_files_names_the_writer(self, name):
        reference = _section(WRITE_TERRITORY.read_text(encoding="utf-8"), "## Files")
        rows = [ln for ln in reference.split("\n")
                if ln.startswith("|") and f"registries/{name}" in ln]
        assert rows, f"no row of «Files» for {name}"
        assert any("spec_sections.py" in r for r in rows)

    def test_schema_source_type_example_names_registry_ids(self):
        schema = json.loads((REPO / V2_JSON).read_text(encoding="utf-8"))
        desc = schema["$defs"]["source_entry"]["properties"]["source_type"]["description"]
        assert "plaud" in desc and "claude-sessions" in desc
        assert "manual" not in desc
        assert not re.search(r"claude-session\b(?!s)", desc)


# --------------------------------------------------------------------------- #
# review-fix round A (opus 2): the registries PR 1 requires are required
# --------------------------------------------------------------------------- #
#
# One table in `check_registries.py` names the registries a header is required
# on — PR 1: `CONCEPT_TYPES.md`, `.engine-manifest.yml`, `dev/glossary.md`,
# `AUDIENCES.template.md`, `DOMAINS.template.md` (later PRs add rows) — and
# marks the spec-bearing ones. `registry-headers`: a required registry present
# without a header is red; absent, it could not be read (exit 2); a row that is
# a `template:` entry is required in an authoring tree only (in a released clone
# that registry is owner data at its stripped path). `template-live`: each
# spec-bearing row must be a `template:` entry whose header declares
# `spec_sections:` — dropping the declaration, the header or the manifest entry
# is red, never a silent pass.

def _manifest_without_header(text: str) -> str:
    lines = text.split("\n")
    start = lines.index("registry:")
    end = next(i for i in range(start + 1, len(lines)) if lines[i].startswith("  checked_by:"))
    return "\n".join(lines[:start] + lines[end + 1:])


HEADERLESS_TEMPLATE = "---\nlast_updated: 2026-05-02\n---\n" + fx.body(**fx.V1)


def _without_header(rel: str, root_manifest: str) -> dict:
    if rel == ".engine-manifest.yml":
        return {rel: _manifest_without_header(root_manifest)}
    if rel in SPEC_TEMPLATES:
        return {rel: HEADERLESS_TEMPLATE}
    return {rel: "---\ntitle: No header\n---\n\n# No header\n"}


def _default_manifest() -> str:
    return fx.manifest_text(
        engine=(".engine-manifest.yml", "scripts/", "dev/", CONCEPT_TYPES_REL,
                "zettelkasten/_system/registries/WIDGETS.md",
                "zettelkasten/_system/registries/widgets.yml"),
        templates=SPEC_TEMPLATES, exclude=("zettelkasten/_system/state/",))


def _released_manifest() -> str:
    """A released clone's manifest: the same `template:` entries, their
    template sources absent from the tree."""
    return fx.manifest_text(engine=(".engine-manifest.yml", "scripts/", "dev/", CONCEPT_TYPES_REL),
                            templates=SPEC_TEMPLATES, exclude=("zettelkasten/_system/state/",))


class TestRequiredRegistries:
    def test_every_required_registry_with_its_header_is_green(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {})
        _assert_exit(_run(root, "registry-headers"), 0)
        _assert_exit(_run(root, "template-live"), 0)

    @pytest.mark.parametrize("rel", REQUIRED)
    def test_a_required_registry_without_its_header_is_red(self, tmp_path, rel):
        files = _without_header(rel, _default_manifest())
        root = _structural_repo(tmp_path / "r", files,
                                manifest=files.get(".engine-manifest.yml"))
        out = _assert_exit(_run(root, "registry-headers"), 1)
        assert rel.rsplit("/", 1)[-1] in out, out

    @pytest.mark.parametrize("rel", REQUIRED_MD_ENGINE)
    def test_an_absent_required_registry_cannot_run(self, tmp_path, rel):
        root = _structural_repo(tmp_path / "r", {rel: None})
        out = _assert_exit(_run(root, "registry-headers"), 2)
        assert rel.rsplit("/", 1)[-1] in out, out

    @pytest.mark.parametrize("rel", SPEC_TEMPLATES)
    def test_template_live_red_when_a_spec_declaration_is_dropped(self, tmp_path, rel):
        """The header stays complete; only `spec_sections` / `owner_sections`
        go — today that silently turns the comparison off."""
        root = _structural_repo(tmp_path / "r", {
            rel: fx.header(spec=None, owner=None) + fx.body(**fx.V1)})
        out = _assert_exit(_run(root, "template-live"), 1)
        assert rel.rsplit("/", 1)[-1] in out, out

    @pytest.mark.parametrize("rel", SPEC_TEMPLATES)
    def test_template_live_red_when_the_header_is_dropped(self, tmp_path, rel):
        root = _structural_repo(tmp_path / "r", {rel: HEADERLESS_TEMPLATE})
        out = _assert_exit(_run(root, "template-live"), 1)
        assert rel.rsplit("/", 1)[-1] in out, out

    def test_template_live_red_when_the_manifest_drops_a_spec_template(self, tmp_path):
        manifest = fx.manifest_text(
            engine=(".engine-manifest.yml", "scripts/", "dev/", CONCEPT_TYPES_REL),
            templates=(fx.TEMPLATE_REL,), exclude=("zettelkasten/_system/state/",))
        root = _structural_repo(tmp_path / "r", {}, manifest=manifest)
        out = _assert_exit(_run(root, "template-live"), 1)
        assert "DOMAINS.template.md" in out, out

    def test_a_released_tree_does_not_require_the_template_rows(self, tmp_path):
        """In a user's clone AUDIENCES.md / DOMAINS.md are owner data, seeded
        long before the header existed; the engine registries still count."""
        root = fx.released_clone(tmp_path / "clone", seed=fx.live_text(fx.V1))
        fx.write(root, ".engine-manifest.yml", _released_manifest())
        for rel in REQUIRED_MD_ENGINE:
            fx.write(root, rel, _headed(rel))
        fx.commit_all(root, "engine registries")
        _assert_exit(_run(root, "registry-headers"), 0)

    def test_a_released_tree_still_requires_the_engine_rows(self, tmp_path):
        root = fx.released_clone(tmp_path / "clone", seed=fx.live_text(fx.V1))
        fx.write(root, ".engine-manifest.yml", _released_manifest())
        fx.write(root, GLOSSARY_REL, _headed("Glossary"))
        fx.write(root, CONCEPT_TYPES_REL, "---\ntitle: No header\n---\n\n# Concept Types\n")
        fx.commit_all(root, "engine registries")
        out = _assert_exit(_run(root, "registry-headers"), 1)
        assert "CONCEPT_TYPES.md" in out, out

    def test_the_required_set_has_one_home(self):
        """Each required registry is named in exactly one (non-docstring) string
        of check_registries.py — one table both rules read, never two lists."""
        import ast  # noqa: PLC0415
        tree = ast.parse(CHECK.read_text(encoding="utf-8"))
        docstrings = {id(node.body[0].value) for node in ast.walk(tree)
                      if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef))
                      and node.body and isinstance(node.body[0], ast.Expr)
                      and isinstance(node.body[0].value, ast.Constant)}
        strings = [node.value for node in ast.walk(tree)
                   if isinstance(node, ast.Constant) and isinstance(node.value, str)
                   and id(node) not in docstrings]
        for name in ("CONCEPT_TYPES.md", "glossary.md", "AUDIENCES.template.md",
                     "DOMAINS.template.md"):
            hits = [s for s in strings if name in s]
            assert len(hits) == 1, (name, hits)


# --------------------------------------------------------------------------- #
# review-fix round B (opus 12): a file the rule cannot read is could-not-run
# --------------------------------------------------------------------------- #

class TestUnreadableRegistry:
    RULE = "registry-headers"

    def test_undecodable_required_registry_cannot_run(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {
            CONCEPT_TYPES_REL: b"---\nregistry:\n  identity: \xff\xfe\n---\n"})
        out = _assert_exit(_run(root, self.RULE), 2)
        assert "CONCEPT_TYPES.md" in out, out

    def test_undecodable_scanned_file_cannot_run(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {MD_REGISTRY_REL: b"---\ntitle: \xff\n---\n"})
        out = _assert_exit(_run(root, self.RULE), 2)
        assert "WIDGETS.md" in out, out

    def test_unparseable_header_yaml_cannot_run(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {
            MD_REGISTRY_REL: "---\nregistry:\n  identity: [unclosed\n---\n\n# Widgets\n"})
        out = _assert_exit(_run(root, self.RULE), 2)
        assert "WIDGETS.md" in out, out

    @pytest.mark.skipif(os.name == "nt", reason="chmod does not restrict reads on Windows")
    @pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0,
                        reason="root reads a 000 file anyway")
    def test_unreadable_file_cannot_run(self, tmp_path):
        root = _structural_repo(tmp_path / "r", {MD_REGISTRY_REL: _md_registry()})
        target = root / MD_REGISTRY_REL
        target.chmod(0)
        try:
            out = _assert_exit(_run(root, self.RULE), 2)
        finally:
            target.chmod(0o644)
        assert "WIDGETS.md" in out, out
        assert "Traceback" not in out, out

    def test_readable_files_are_judged(self, tmp_path):
        """SIBLING: the same files, readable, get a verdict."""
        root = _structural_repo(tmp_path / "r", {MD_REGISTRY_REL: _md_registry()})
        _assert_exit(_run(root, self.RULE), 0)


# --------------------------------------------------------------------------- #
# review-fix round C (opus 3): PROCESSED.md, registry side — every id the
# process pipeline can write is a SOURCES id
# --------------------------------------------------------------------------- #
#
# `/minder:mem:process` scans each SOURCES row's `Inbox Path` and moves
# `_sources/inbox/<id>/…` to `_sources/processed/<id>/…` (Step 2.4); engine
# writers drop files into inbox folders by name. So the ids written under
# `processed/` are: the `<id>` segment of every `Inbox Path` cell of the
# template's Active and Reserved tables; every literal `<id>` of
# `_sources/inbox/<id>/` or `_sources/processed/<id>/` in a shipped skill body
# or scheduler prompt (`integrations/{skills,scheduler}/`; `{id}`-style placeholders are not ids); and every
# `engine:` / `template:` entry under `zettelkasten/_sources/{inbox,processed}/
# <id>/`. Each must be an ID in the template's Active, Reserved or Deprecated
# table. A registered id nothing writes is fine.

PROCESS_SKILL = "integrations/skills/minder-mem-process/SKILL.md"
NIGHTLY_PROMPT = "integrations/scheduler/agent-lens-nightly.md"
RESERVED_PLACEHOLDER = "| _(empty)_ | | | | | | | |"


class TestProcessedSourceIds:
    RULE = "telemetry-ids"

    def test_a_skill_naming_an_unregistered_inbox_is_red(self, engine_copy):
        _edit(engine_copy, PROCESS_SKILL, "\n## Step 2.5",
              "\nExports land in `_sources/inbox/planted-drop/` first.\n\n## Step 2.5")
        out = _assert_exit(_run(engine_copy, self.RULE), 1)
        assert "planted-drop" in out and "SKILL.md" in out, out

    def test_a_prompt_naming_an_unregistered_processed_folder_is_red(self, engine_copy):
        text = (engine_copy / NIGHTLY_PROMPT).read_text(encoding="utf-8")
        fx.write(engine_copy, NIGHTLY_PROMPT,
                 text + "\nMove the results to `_sources/processed/planted-done/`.\n")
        fx.commit_all(engine_copy, "plant: prompt")
        out = _assert_exit(_run(engine_copy, self.RULE), 1)
        assert "planted-done" in out, out

    def test_placeholders_and_registered_ids_are_green(self, engine_copy):
        """SIBLING: `{id}` / `<id>` placeholders are not ids; a registered id is."""
        _edit(engine_copy, PROCESS_SKILL, "\n## Step 2.5",
              "\nSee `_sources/inbox/{id}/`, `_sources/processed/<id>/` and "
              "`_sources/inbox/plaud/`.\n\n## Step 2.5")
        _assert_exit(_run(engine_copy, self.RULE), 0)

    def test_an_inbox_path_whose_segment_is_not_its_id_is_red(self, engine_copy):
        """The pipeline mirrors the inbox folder into `processed/`, so the
        folder name — not the ID cell — is what PROCESSED.md records."""
        _edit(engine_copy, SOURCES_TEMPLATE, "| notes | `_sources/inbox/notes/` |",
              "| notes | `_sources/inbox/plain-notes/` |")
        out = _assert_exit(_run(engine_copy, self.RULE), 1)
        assert "plain-notes" in out, out

    def test_a_shipped_inbox_seed_under_an_unregistered_id_is_red(self, engine_copy):
        seed = "zettelkasten/_sources/inbox/planted-seed/README.md"
        fx.write(engine_copy, seed, "# Planted seed\n")
        _edit(engine_copy, ".engine-manifest.yml", "\nengine:\n", f"\nengine:\n  - {seed}\n")
        out = _assert_exit(_run(engine_copy, self.RULE), 1)
        assert "planted-seed" in out, out

    def test_a_registered_id_nothing_writes_is_green(self, engine_copy):
        """SIBLING — the direction is emitter → registry, never the reverse."""
        _edit(engine_copy, SOURCES_TEMPLATE, RESERVED_PLACEHOLDER,
              "| planted-reserved | `_sources/inbox/planted-reserved/` | transcript | flat-md "
              "| auto | — | Planted. | reserved |")
        _assert_exit(_run(engine_copy, self.RULE), 0)
