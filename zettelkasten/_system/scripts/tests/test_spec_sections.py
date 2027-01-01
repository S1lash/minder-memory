"""Tests for scripts/lib/spec_sections.py — the one writer of a live registry's
spec sections (PRE-FLIGHT PR1-D21; SDD §5.5 "The live file's spec sections").

The declared `spec_sections:` of a spec-bearing registry are engine text inside
an owner file. The writer replaces exactly those sections with the template's
bytes, keeps the live file's frontmatter and every owner slice byte-identical in
the file's own newline convention, and rewrites only when the live spec text
equals the current template or an engine-written blob of the clone's own
lineage. Anything else is refused with no write.

Coverage (the PR1-D21 test list):
- `classification` refuses an unclassified heading, a doubly-classified one
  and an unclassified `_preamble`; a heading inside a fence needs no
  classification
- `_preamble` (the `# Title` line and prose before the first `##`) is a spec
  section the writer replaces; frontmatter is preserved byte for byte
- reconcile: unchanged; rewritten from an older template blob in an authoring
  repository; an LF file and a CRLF file, each with frontmatter and owner slices
  byte-identical (asserted on bytes); a mixed file refused; idempotent second
  run; every pair from the manifest when no path is named
- refusals, each with no write, naming EVERY spec section whose live text
  matches neither the current template nor any provenance version (and no
  section that does): an owner heading inside a spec region, edited
  spec prose (uncommitted and committed), a blob from an owner's commit offered
  as provenance (released clone), a duplicated owner heading, unpaired markers
- a released clone: the seed (root commit) is provenance and `--template-ref`
  supplies the template text; without it the writer cannot run
- a Cyrillic repository path
- the maintainer's own live files are reconciled (AC6)

CLI contract pinned here (PR1-D1 result protocol): `--check` exits 0 when
nothing differs, 1 when a file differs or would be refused; `--apply` exits 0
when nothing was to do or the write was done, 1 when refused; 2 = could not run.

Every fixture repository runs a copy of the engine's `scripts/lib/` from inside
itself, with the working directory at its root, so the writer resolves the
fixture whether it locates its repository from its own path or from the cwd.
"""

from __future__ import annotations

import importlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests import _spec_fixture as fx  # type: ignore

WRITER_REL = "scripts/lib/spec_sections.py"


def _engine_writer_module():
    """The engine's own module; red until it exists."""
    lib_parent = str(fx.REPO / "scripts")
    if lib_parent not in sys.path:
        sys.path.insert(0, lib_parent)
    try:
        return importlib.import_module("lib.spec_sections")
    except ModuleNotFoundError as exc:  # pragma: no cover - the red state
        pytest.fail(f"scripts/lib/spec_sections.py is missing: {exc}")


def _run(root: Path, *args: str) -> subprocess.CompletedProcess:
    writer = root / WRITER_REL
    if not writer.is_file():
        pytest.fail(f"{WRITER_REL} is missing from the engine (copied from {fx.ENGINE_LIB})")
    return subprocess.run(
        [sys.executable, str(writer), *args],
        cwd=str(root), capture_output=True, timeout=120,
        env={**os.environ, **fx.GIT_ENV},
    )


def _out(proc: subprocess.CompletedProcess) -> str:
    return (proc.stdout + proc.stderr).decode("utf-8", "replace")


def _bytes(root: Path, rel: str = fx.LIVE_REL) -> bytes:
    return (root / rel).read_bytes()


def _advance_template(root: Path, version: dict = fx.V2, *, commit: bool = True) -> None:
    """A newer template; committed alone, so an uncommitted live edit stays so."""
    fx.write(root, fx.TEMPLATE_REL, fx.template_text(version))
    if commit:
        fx.git(root, "add", "--", fx.TEMPLATE_REL)
        fx.git(root, "commit", "-q", "-m", "engine: template v2")


# --------------------------------------------------------------------------- #
# classification
# --------------------------------------------------------------------------- #

class TestClassification:
    def test_total_classification_is_accepted(self):
        mod = _engine_writer_module()
        mod.classification(fx.template_text(fx.V1))

    def test_fenced_hash_line_needs_no_classification(self):
        """SIBLING of the refusals: `# not a heading` inside ``` is not a heading."""
        mod = _engine_writer_module()
        text = fx.template_text(fx.V1)
        assert "# not a heading" in text
        mod.classification(text)

    def test_unclassified_heading_is_refused(self):
        mod = _engine_writer_module()
        spec = tuple(h for h in fx.SPEC_HEADINGS if h != "## Examples")
        text = fx.header(spec=spec) + fx.body(**fx.V1)
        with pytest.raises(Exception) as info:
            mod.classification(text)
        assert "## Examples" in str(info.value)

    def test_unclassified_preamble_is_refused(self):
        """The text before the first `##` is the section `_preamble`."""
        mod = _engine_writer_module()
        spec = tuple(h for h in fx.SPEC_HEADINGS if h != fx.PREAMBLE)
        text = fx.header(spec=spec) + fx.body(**fx.V1)
        with pytest.raises(Exception) as info:
            mod.classification(text)
        assert fx.PREAMBLE in str(info.value)

    def test_heading_in_both_lists_is_refused(self):
        mod = _engine_writer_module()
        text = fx.header(owner=("## Extensions", "## Examples")) + fx.body(**fx.V1)
        with pytest.raises(Exception) as info:
            mod.classification(text)
        assert "## Examples" in str(info.value)


# --------------------------------------------------------------------------- #
# reconcile in an authoring repository
# --------------------------------------------------------------------------- #

class TestAuthoringReconcile:
    def test_unchanged_when_live_spec_equals_template(self, tmp_path):
        root = fx.authoring_repo(tmp_path / "repo")
        before = _bytes(root)
        check = _run(root, "--check", fx.LIVE_REL)
        assert check.returncode == 0, _out(check)
        apply = _run(root, "--apply", fx.LIVE_REL)
        assert apply.returncode == 0, _out(apply)
        assert _bytes(root) == before

    def test_rewritten_from_an_older_committed_template_blob(self, tmp_path):
        root = fx.authoring_repo(tmp_path / "repo")
        _advance_template(root)
        check = _run(root, "--check", fx.LIVE_REL)
        assert check.returncode == 1, _out(check)
        assert "AUDIENCES.md" in _out(check)
        assert _bytes(root) == fx.live_text(fx.V1).encode("utf-8"), "--check never writes"

        apply = _run(root, "--apply", fx.LIVE_REL)
        assert apply.returncode == 0, _out(apply)
        assert _bytes(root) == fx.expected_rewrite(fx.V2).encode("utf-8")

    def test_preamble_is_spec_text_the_writer_replaces(self, tmp_path):
        """A newer title prose reaches the live file; its frontmatter does not move."""
        root = fx.authoring_repo(tmp_path / "repo")
        _advance_template(root, fx.V3)
        apply = _run(root, "--apply", fx.LIVE_REL)
        assert apply.returncode == 0, _out(apply)
        assert _bytes(root) == fx.expected_rewrite(fx.V3).encode("utf-8")

    def test_working_tree_template_is_the_target_without_a_commit(self, tmp_path):
        """The authoring tree's template text comes from the working tree."""
        root = fx.authoring_repo(tmp_path / "repo")
        _advance_template(root, commit=False)
        apply = _run(root, "--apply", fx.LIVE_REL)
        assert apply.returncode == 0, _out(apply)
        assert _bytes(root) == fx.expected_rewrite(fx.V2).encode("utf-8")

    def test_second_apply_is_a_no_op(self, tmp_path):
        root = fx.authoring_repo(tmp_path / "repo")
        _advance_template(root)
        assert _run(root, "--apply", fx.LIVE_REL).returncode == 0
        first = _bytes(root)
        again = _run(root, "--apply", fx.LIVE_REL)
        assert again.returncode == 0, _out(again)
        assert _bytes(root) == first
        check = _run(root, "--check", fx.LIVE_REL)
        assert check.returncode == 0, _out(check)

    def test_crlf_live_file_keeps_its_convention_and_owner_bytes(self, tmp_path):
        root = fx.authoring_repo(tmp_path / "repo", live=fx.to_crlf(fx.live_text(fx.V1)))
        _advance_template(root)
        apply = _run(root, "--apply", fx.LIVE_REL)
        assert apply.returncode == 0, _out(apply)
        got = _bytes(root)
        assert got == fx.to_crlf(fx.expected_rewrite(fx.V2))
        assert b"\n" not in got.replace(b"\r\n", b""), "no bare LF introduced"

    def test_lf_live_file_gains_no_carriage_return(self, tmp_path):
        """SIBLING of the CRLF case: an LF file stays LF."""
        root = fx.authoring_repo(tmp_path / "repo")
        _advance_template(root)
        assert _run(root, "--apply", fx.LIVE_REL).returncode == 0
        assert b"\r" not in _bytes(root)

    def test_frontmatter_and_owner_slice_are_byte_identical(self, tmp_path):
        """Asserted on raw bytes, independently of the writer's own splitter."""
        root = fx.authoring_repo(tmp_path / "repo")
        _advance_template(root)
        assert _run(root, "--apply", fx.LIVE_REL).returncode == 0
        got = _bytes(root)
        assert got.startswith(fx.LIVE_FRONTMATTER.encode("utf-8"))
        assert fx.EXTENSIONS_OWNED.encode("utf-8") in got
        assert fx.EXTENSIONS_TEMPLATE.encode("utf-8") not in got
        assert b"registry:" not in got, "the template's header is not carried into the live file"

    def test_mixed_newline_file_is_refused_with_no_write(self, tmp_path):
        lf = fx.live_text(fx.V1)
        head, tail = lf.split("## Format\n", 1)
        mixed = head.replace("\n", "\r\n").encode("utf-8") + ("## Format\n" + tail).encode("utf-8")
        root = fx.authoring_repo(tmp_path / "repo", live=mixed)
        _advance_template(root)
        apply = _run(root, "--apply", fx.LIVE_REL)
        assert apply.returncode == 1, _out(apply)
        assert _bytes(root) == mixed
        assert "AUDIENCES.md" in _out(apply)

    def test_every_declared_pair_when_no_path_is_named(self, tmp_path):
        """Pairs come from the manifest's `template:` entries whose header declares
        `spec_sections:`; a template without them is never touched."""
        root = tmp_path / "repo"
        fx.init_repo(root)
        fx.copy_engine_lib(root)
        fx.write(root, ".engine-manifest.yml", fx.manifest_text(
            templates=(fx.TEMPLATE_REL, fx.SECOND_TEMPLATE_REL, fx.PLAIN_TEMPLATE_REL)))
        for template, live in ((fx.TEMPLATE_REL, fx.LIVE_REL),
                               (fx.SECOND_TEMPLATE_REL, fx.SECOND_LIVE_REL)):
            fx.write(root, template, fx.template_text(fx.V1))
            fx.write(root, live, fx.live_text(fx.V1))
        fx.write(root, fx.PLAIN_TEMPLATE_REL, fx.PLAIN_TEMPLATE)
        plain_live = "# Tag Registry\n\nEntirely the owner's text.\n"
        fx.write(root, fx.PLAIN_LIVE_REL, plain_live)
        fx.commit_all(root, "v1")
        for template in (fx.TEMPLATE_REL, fx.SECOND_TEMPLATE_REL):
            fx.write(root, template, fx.template_text(fx.V2))
        fx.commit_all(root, "v2")

        apply = _run(root, "--apply")
        assert apply.returncode == 0, _out(apply)
        expected = fx.expected_rewrite(fx.V2).encode("utf-8")
        assert _bytes(root, fx.LIVE_REL) == expected
        assert _bytes(root, fx.SECOND_LIVE_REL) == expected
        assert _bytes(root, fx.PLAIN_LIVE_REL) == plain_live.encode("utf-8")

    def test_write_leaves_no_temporary_file(self, tmp_path):
        root = fx.authoring_repo(tmp_path / "repo")
        _advance_template(root)
        folder = (root / fx.LIVE_REL).parent
        before = sorted(p.name for p in folder.iterdir())
        assert _run(root, "--apply", fx.LIVE_REL).returncode == 0
        assert sorted(p.name for p in folder.iterdir()) == before

    def test_cyrillic_repository_path(self, tmp_path):
        root = fx.authoring_repo(tmp_path / "база-клон")
        _advance_template(root)
        apply = _run(root, "--apply", fx.LIVE_REL)
        assert apply.returncode == 0, _out(apply)
        assert _bytes(root) == fx.expected_rewrite(fx.V2).encode("utf-8")


# --------------------------------------------------------------------------- #
# refusals — nothing is written, the message names the file and the remedy
# --------------------------------------------------------------------------- #

def _assert_refused(root: Path, before: bytes, *, section: str | None = None) -> str:
    apply = _run(root, "--apply", fx.LIVE_REL)
    out = _out(apply)
    assert apply.returncode == 1, out
    assert _bytes(root) == before, "a refusal writes nothing"
    assert "AUDIENCES.md" in out
    if section is not None:
        assert section in out, f"the message names the first differing section {section!r}"
    check = _run(root, "--check", fx.LIVE_REL)
    assert check.returncode == 1, _out(check)
    return out


class TestRefusals:
    def test_owner_heading_inside_a_spec_region(self, tmp_path):
        live = fx.live_text(fx.V1).replace(
            "Tags say who may see a thing.\n",
            "Tags say who may see a thing.\n\n### My own aside\n\nOwner words.\n")
        root = fx.authoring_repo(tmp_path / "repo", live=live)
        _advance_template(root)
        # `## Semantics` itself still equals v1 (a section ends at the next
        # heading of any level); the text no engine version holds is the
        # undeclared heading's, so that is what the refusal names.
        out = _assert_refused(root, live.encode("utf-8"), section="### My own aside")
        assert "Extensions" in out, "the remedy names the owner section to move the text into"

    def test_edited_spec_prose_uncommitted(self, tmp_path):
        root = fx.authoring_repo(tmp_path / "repo")
        edited = fx.live_text(fx.V1).replace("Whitelist of audience tags.", "Whitelist of my own tags.")
        fx.write(root, fx.LIVE_REL, edited)
        _advance_template(root)
        out = _assert_refused(root, edited.encode("utf-8"), section=fx.PREAMBLE)
        assert "Extensions" in out

    def test_refusal_names_every_unmatched_section_and_only_those(self, tmp_path):
        """`_preamble` and `## Format` match no engine version; `## Semantics`
        merely lags (it equals the committed v1 template) and is not named."""
        root = fx.authoring_repo(tmp_path / "repo")
        edited = (fx.live_text(fx.V1)
                  .replace("Whitelist of audience tags.", "Whitelist of my own tags.")
                  .replace("Rows are pipe tables.", "Rows are my tables."))
        fx.write(root, fx.LIVE_REL, edited)
        _advance_template(root)
        out = _assert_refused(root, edited.encode("utf-8"), section=fx.PREAMBLE)
        assert "## Format" in out
        assert "## Semantics" not in out

    def test_a_committed_owner_edit_of_the_live_file_is_not_provenance(self, tmp_path):
        """The live path's own history is the owner's, not the engine's: a blob
        there never licenses a rewrite in the authoring tree either."""
        root = fx.authoring_repo(tmp_path / "repo")
        edited = fx.live_text(fx.V1).replace("Whitelist of audience tags.", "Whitelist of my own tags.")
        fx.write(root, fx.LIVE_REL, edited)
        fx.commit_all(root, "owner: my wording")
        _advance_template(root)
        _assert_refused(root, edited.encode("utf-8"), section=fx.PREAMBLE)

    def test_duplicated_owner_heading(self, tmp_path):
        live = fx.live_text(fx.V1, extensions=fx.EXTENSIONS_OWNED + fx.EXTENSIONS_OWNED)
        root = fx.authoring_repo(tmp_path / "repo", live=live)
        _advance_template(root)
        _assert_refused(root, live.encode("utf-8"))

    def test_missing_owner_heading(self, tmp_path):
        live = fx.live_text(fx.V1, extensions="")
        root = fx.authoring_repo(tmp_path / "repo", live=live)
        _advance_template(root)
        _assert_refused(root, live.encode("utf-8"))

    def test_unpaired_extension_markers(self, tmp_path):
        live = fx.live_text(fx.V1).replace("<!-- END extensions -->\n", "")
        root = fx.authoring_repo(tmp_path / "repo", live=live)
        _advance_template(root)
        _assert_refused(root, live.encode("utf-8"))


# --------------------------------------------------------------------------- #
# a released clone — provenance is the seed; the caller supplies the template
# --------------------------------------------------------------------------- #

class TestReleasedClone:
    def test_seed_is_provenance_and_the_ref_supplies_the_template(self, tmp_path):
        clone = fx.released_clone(tmp_path / "clone")
        owned = fx.header() + fx.body(extensions=fx.EXTENSIONS_OWNED, **fx.V1)
        fx.write(clone, fx.LIVE_REL, owned)
        fx.commit_all(clone, "owner: my audiences")
        ref = fx.fetch_upstream_ref(clone, fx.template_text(fx.V2))

        check = _run(clone, "--check", "--template-ref", ref, fx.LIVE_REL)
        assert check.returncode == 1, _out(check)
        apply = _run(clone, "--apply", "--template-ref", ref, fx.LIVE_REL)
        assert apply.returncode == 0, _out(apply)
        assert _bytes(clone) == fx.expected_rewrite(fx.V2, frontmatter=fx.header()).encode("utf-8")

    def test_already_current_clone_is_unchanged(self, tmp_path):
        clone = fx.released_clone(tmp_path / "clone")
        owned = fx.header() + fx.body(extensions=fx.EXTENSIONS_OWNED, **fx.V2)
        fx.write(clone, fx.LIVE_REL, owned)
        fx.commit_all(clone, "owner: my audiences")
        ref = fx.fetch_upstream_ref(clone, fx.template_text(fx.V2))
        apply = _run(clone, "--apply", "--template-ref", ref, fx.LIVE_REL)
        assert apply.returncode == 0, _out(apply)
        assert _bytes(clone) == owned.encode("utf-8")

    def test_owner_commit_is_not_provenance(self, tmp_path):
        """PR1-F54: in a user's clone the lineage holds the seed and the owner's
        own commits; an owner commit's blob never licenses a rewrite."""
        clone = fx.released_clone(tmp_path / "clone")
        edited = (fx.header()
                  + fx.body(extensions=fx.EXTENSIONS_OWNED, **fx.V1)
                  ).replace("Whitelist of audience tags.", "Whitelist of my own tags.")
        fx.write(clone, fx.LIVE_REL, edited)
        fx.commit_all(clone, "owner: my wording")
        ref = fx.fetch_upstream_ref(clone, fx.template_text(fx.V2))
        apply = _run(clone, "--apply", "--template-ref", ref, fx.LIVE_REL)
        assert apply.returncode == 1, _out(apply)
        assert _bytes(clone) == edited.encode("utf-8")
        assert fx.PREAMBLE in _out(apply)

    def test_released_clone_without_a_template_ref_cannot_run(self, tmp_path):
        clone = fx.released_clone(tmp_path / "clone")
        before = _bytes(clone)
        apply = _run(clone, "--apply", fx.LIVE_REL)
        assert apply.returncode == 2, _out(apply)
        assert _bytes(clone) == before


# --------------------------------------------------------------------------- #
# the maintainer's own files (AC6)
# --------------------------------------------------------------------------- #

def test_maintainer_live_files_are_reconciled():
    """`python3 scripts/lib/spec_sections.py --check` exits 0 on this repository."""
    writer = fx.REPO / WRITER_REL
    if not writer.is_file():
        pytest.fail(f"{WRITER_REL} is missing")
    proc = subprocess.run([sys.executable, str(writer), "--check"], cwd=str(fx.REPO),
                          capture_output=True, timeout=120)
    assert proc.returncode == 0, _out(proc)


# --------------------------------------------------------------------------- #
# review-fix round K (codex P1-1): provenance in a released clone is the
# shipped spec-section history, never the clone's git history
# --------------------------------------------------------------------------- #
#
# The engine ships `zettelkasten/_system/registries/spec-sections-history.json`
# (`fx.HISTORY_REL`): `{<template path>: {<section name>: [sha256 hex, ...]}}`,
# a section named as `split` names it (`_preamble`, or the heading line with
# its `#` marks), the hash taken over the spec segment's text exactly as
# `split` yields it, LF-normalised, UTF-8; keys sorted, lists sorted and
# unique, two-space indent, trailing newline (`fx.history_json`).
#
# In a released clone the writer accepts a live spec section iff it equals the
# current template's or its hash is listed under its name in the working-tree
# history file. No git blob — the root commit included — is provenance there.
# A released clone without the file cannot run (exit 2). The authoring tree
# keeps its git-log provenance (the tests above), and generates the file with
# `--write-history`. The `spec-history` verify row keeps the file complete.


def _skeleton_release(skeleton: Path, version: dict, covered: tuple) -> None:
    """One public release of the skeleton: the live path as release writes it
    (the template's text, `.template` stripped) and the history it ships."""
    fx.write(skeleton, fx.LIVE_REL, fx.template_text(version))
    fx.write(skeleton, fx.HISTORY_REL, fx.history_json([fx.template_text(v) for v in covered]))
    fx.commit_all(skeleton, f"release {len(covered)}")


def _land_engine_history(clone: Path, covered: tuple) -> None:
    """What an update lands: the engine's history file. The live path is owner
    data; the update never writes it."""
    fx.write(clone, fx.HISTORY_REL, fx.history_json([fx.template_text(v) for v in covered]))
    fx.commit_all(clone, "engine update")


def _owned(version: dict) -> str:
    return fx.header() + fx.body(extensions=fx.EXTENSIONS_OWNED, **version)


class TestReleasedCloneHistory:
    def test_a_git_clone_seeded_after_the_first_release_reconciles(self, tmp_path):
        """codex P1-1: `git clone` of the skeleton keeps the skeleton's FIRST
        commit as its root, so a user who cloned at release 2 has a root blob
        (release 1) that is not their seed. Their seed is still engine text, and
        the shipped history says so."""
        skeleton = tmp_path / "skeleton"
        fx.init_repo(skeleton)
        fx.copy_engine_lib(skeleton)
        fx.write(skeleton, ".engine-manifest.yml", fx.manifest_text())
        _skeleton_release(skeleton, fx.V1, (fx.V1,))
        _skeleton_release(skeleton, fx.V2, (fx.V1, fx.V2))

        clone = tmp_path / "clone"
        fx.git(tmp_path, "clone", "-q", str(skeleton), str(clone))
        fx.write(clone, fx.LIVE_REL, _owned(fx.V2))
        fx.commit_all(clone, "owner: my audiences")
        _land_engine_history(clone, (fx.V1, fx.V2, fx.V3))
        ref = fx.fetch_upstream_ref(clone, fx.template_text(fx.V3))

        check = _run(clone, "--check", "--template-ref", ref, fx.LIVE_REL)
        assert check.returncode == 1, _out(check)
        assert "DIFFERS" in _out(check), "a lagging seed differs; it is not refused"
        apply = _run(clone, "--apply", "--template-ref", ref, fx.LIVE_REL)
        assert apply.returncode == 0, _out(apply)
        assert _bytes(clone) == fx.expected_rewrite(fx.V3, frontmatter=fx.header()).encode("utf-8")

    def test_a_template_clone_reconciles(self, tmp_path):
        """SIBLING: a GitHub template clone — one squashed root commit holding
        the skeleton at release 2."""
        clone = fx.released_clone(tmp_path / "clone", seed=fx.template_text(fx.V2),
                                  history=(fx.V1, fx.V2))
        fx.write(clone, fx.LIVE_REL, _owned(fx.V2))
        fx.commit_all(clone, "owner: my audiences")
        _land_engine_history(clone, (fx.V1, fx.V2, fx.V3))
        ref = fx.fetch_upstream_ref(clone, fx.template_text(fx.V3))
        apply = _run(clone, "--apply", "--template-ref", ref, fx.LIVE_REL)
        assert apply.returncode == 0, _out(apply)
        assert _bytes(clone) == fx.expected_rewrite(fx.V3, frontmatter=fx.header()).encode("utf-8")

    def test_an_older_seed_than_the_last_release_reconciles(self, tmp_path):
        """SIBLING: a clone seeded at release 1 jumps straight to release 3."""
        clone = fx.released_clone(tmp_path / "clone", history=(fx.V1,))
        fx.write(clone, fx.LIVE_REL, _owned(fx.V1))
        fx.commit_all(clone, "owner: my audiences")
        _land_engine_history(clone, (fx.V1, fx.V2, fx.V3))
        ref = fx.fetch_upstream_ref(clone, fx.template_text(fx.V3))
        apply = _run(clone, "--apply", "--template-ref", ref, fx.LIVE_REL)
        assert apply.returncode == 0, _out(apply)
        assert _bytes(clone) == fx.expected_rewrite(fx.V3, frontmatter=fx.header()).encode("utf-8")

    def test_an_owner_edit_in_the_root_commit_is_refused(self, tmp_path):
        """A root commit is not provenance: a user who edited the spec text
        before their first commit made that text theirs. No version the engine
        shipped holds it, so it is refused and nothing is written."""
        edited = _owned(fx.V2).replace("Whitelist of audience tags.", "Whitelist of my own tags.")
        clone = fx.released_clone(tmp_path / "clone", seed=edited, history=(fx.V1, fx.V2))
        _land_engine_history(clone, (fx.V1, fx.V2, fx.V3))
        ref = fx.fetch_upstream_ref(clone, fx.template_text(fx.V3))
        apply = _run(clone, "--apply", "--template-ref", ref, fx.LIVE_REL)
        out = _out(apply)
        assert apply.returncode == 1, out
        assert _bytes(clone) == edited.encode("utf-8"), "a refusal writes nothing"
        assert fx.PREAMBLE in out, "the refusal names the section no shipped version holds"

    def test_a_released_clone_without_the_history_file_cannot_run(self, tmp_path):
        clone = fx.released_clone(tmp_path / "clone", history=None)
        before = _bytes(clone)
        ref = fx.fetch_upstream_ref(clone, fx.template_text(fx.V2))
        for mode in ("--check", "--apply"):
            proc = _run(clone, mode, "--template-ref", ref, fx.LIVE_REL)
            assert proc.returncode == 2, _out(proc)
            assert "spec-sections-history.json" in _out(proc), _out(proc)
        assert _bytes(clone) == before

    def test_a_history_file_that_is_not_json_cannot_run(self, tmp_path):
        clone = fx.released_clone(tmp_path / "clone")
        fx.write(clone, fx.HISTORY_REL, "{not json\n")
        fx.commit_all(clone, "damaged")
        before = _bytes(clone)
        ref = fx.fetch_upstream_ref(clone, fx.template_text(fx.V2))
        proc = _run(clone, "--apply", "--template-ref", ref, fx.LIVE_REL)
        assert proc.returncode == 2, _out(proc)
        assert "spec-sections-history.json" in _out(proc)
        assert _bytes(clone) == before


# ---- the generator -------------------------------------------------------- #

class TestWriteHistory:
    def test_writes_every_committed_template_version(self, tmp_path):
        root = fx.authoring_repo(tmp_path / "repo")
        _advance_template(root, fx.V2)
        proc = _run(root, "--write-history")
        assert proc.returncode == 0, _out(proc)
        path = root / fx.HISTORY_REL
        assert path.is_file(), f"--write-history wrote no {fx.HISTORY_REL}"
        assert json.loads(path.read_text(encoding="utf-8")) == fx.history_data(
            [fx.template_text(fx.V1), fx.template_text(fx.V2)])

    def test_bytes_are_deterministic_and_a_rerun_is_byte_identical(self, tmp_path):
        root = fx.authoring_repo(tmp_path / "repo")
        _advance_template(root, fx.V2)
        assert _run(root, "--write-history").returncode == 0
        first = (root / fx.HISTORY_REL).read_bytes()
        assert first == fx.history_json([fx.template_text(fx.V1),
                                         fx.template_text(fx.V2)]).encode("utf-8")
        assert _run(root, "--write-history").returncode == 0
        assert (root / fx.HISTORY_REL).read_bytes() == first

    def test_includes_the_uncommitted_working_tree_template(self, tmp_path):
        """Generating before the commit that changes the template leaves the
        `spec-history` row green on that commit."""
        root = fx.authoring_repo(tmp_path / "repo")
        _advance_template(root, fx.V3, commit=False)
        assert _run(root, "--write-history").returncode == 0
        data = json.loads((root / fx.HISTORY_REL).read_text(encoding="utf-8"))
        assert data == fx.history_data([fx.template_text(fx.V1), fx.template_text(fx.V3)])

    def test_a_template_version_without_a_header_is_split_by_the_current_one(self, tmp_path):
        """The real templates gained their `registry:` header in this PR: every
        earlier blob has none, and is split by today's classification."""
        root = fx.authoring_repo(tmp_path / "repo",
                                 template_v1=fx.LIVE_FRONTMATTER + fx.body(**fx.V1))
        _advance_template(root, fx.V2)
        assert _run(root, "--write-history").returncode == 0, "the headerless blob is history"
        data = json.loads((root / fx.HISTORY_REL).read_text(encoding="utf-8"))
        v1 = fx.section_hashes(fx.template_text(fx.V1))
        for name, digest in v1.items():
            assert digest in data[fx.TEMPLATE_REL][name], name

    def test_cannot_run_in_a_released_clone(self, tmp_path):
        clone = fx.released_clone(tmp_path / "clone")
        before = (clone / fx.HISTORY_REL).read_bytes()
        proc = _run(clone, "--write-history")
        assert proc.returncode == 2, _out(proc)
        assert (clone / fx.HISTORY_REL).read_bytes() == before


# ---- the `spec-history` verify row ---------------------------------------- #

def _rows_module():
    from tests import _registry_rows as RR  # type: ignore  # noqa: PLC0415
    return RR


def _history_row():
    RR = _rows_module()
    rows = RR.invariants().rows_by_id()
    assert "spec-history" in rows, "the registry has no `spec-history` row"
    return RR, rows["spec-history"]


def _history_tree(root: Path, *, versions=(fx.V1, fx.V2), history=None) -> Path:
    """An authoring tree whose template went through `versions` (each a
    commit), carrying the engine's whole `scripts/` so the row's adapter runs
    the tree's own gate, and a history file covering `history` (default: the
    same versions)."""
    fx.init_repo(root)
    shutil.copytree(fx.REPO / "scripts", root / "scripts",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    fx.write(root, ".engine-manifest.yml",
             fx.manifest_text(engine=("scripts/", fx.HISTORY_REL)))
    fx.write(root, fx.LIVE_REL, fx.live_text(versions[-1]))
    for version in versions:
        fx.write(root, fx.TEMPLATE_REL, fx.template_text(version))
        fx.commit_all(root, "template")
    covered = versions if history is None else history
    if covered != ():
        fx.write(root, fx.HISTORY_REL, fx.history_json([fx.template_text(v) for v in covered]))
    fx.commit_all(root, "history")
    return root


def _row_status(root: Path) -> tuple:
    RR, row = _history_row()
    assert row.status == "active" and row.pr == 1 and row.scope == "authoring", row
    result = row.run(root)
    return RR.status_of(result), getattr(result, "reason", None)


class TestSpecHistoryRow:
    def test_complete_history_is_green(self, tmp_path):
        status, reason = _row_status(_history_tree(tmp_path / "repo"))
        assert status == "green", reason

    def test_extra_hashes_are_green(self, tmp_path):
        """A history may list more than this clone's git log holds — a
        throwaway copy of the real tree has one commit and the full file."""
        root = _history_tree(tmp_path / "repo", history=(fx.V1, fx.V2, fx.V3))
        status, reason = _row_status(root)
        assert status == "green", reason

    def test_missing_the_working_tree_template_is_red(self, tmp_path):
        root = _history_tree(tmp_path / "repo")
        fx.write(root, fx.TEMPLATE_REL, fx.template_text(fx.V3))   # not regenerated
        status, reason = _row_status(root)
        assert status == "red", reason

    def test_missing_a_historical_version_is_red(self, tmp_path):
        root = _history_tree(tmp_path / "repo", history=(fx.V2,))
        status, reason = _row_status(root)
        assert status == "red", reason

    def test_a_missing_file_is_red(self, tmp_path):
        root = _history_tree(tmp_path / "repo", history=())
        assert not (root / fx.HISTORY_REL).exists()
        status, reason = _row_status(root)
        assert status == "red", reason


def test_the_real_history_file_ships_as_engine():
    sys.path.insert(0, str(fx.REPO / "scripts"))
    from lib import manifest as manifest_lib  # noqa: PLC0415
    manifest = manifest_lib.load_manifest(fx.REPO)
    assert (fx.REPO / fx.HISTORY_REL).is_file(), f"{fx.HISTORY_REL} is not in the tree"
    found = manifest_lib.classify(fx.HISTORY_REL, manifest)
    assert found and found[0] == "engine", found


def test_the_real_history_row_is_green():
    proc = subprocess.run([sys.executable, str(fx.REPO / "scripts" / "verify.py"),
                           "--only", "spec-history"], cwd=str(fx.REPO),
                          capture_output=True, timeout=300)
    assert proc.returncode == 0, _out(proc)


# ---- review-fix round O (codex-work-2 P2): the history only grows ---------- #

class TestHistoryOnlyGrows:
    def test_write_keeps_a_hash_the_history_no_longer_yields(self, tmp_path):
        """A hash already shipped stays: a user seeded from that release must
        keep reconciling, whatever the git log of this clone still holds."""
        root = fx.authoring_repo(tmp_path / "repo")
        _advance_template(root, fx.V2)
        fx.write(root, fx.HISTORY_REL, fx.history_json([fx.template_text(fx.V3)]))
        fx.commit_all(root, "a history carrying a version this log never held")
        proc = _run(root, "--write-history")
        assert proc.returncode == 0, _out(proc)
        data = json.loads((root / fx.HISTORY_REL).read_text(encoding="utf-8"))
        assert data == fx.history_data([fx.template_text(v) for v in (fx.V1, fx.V2, fx.V3)])

    def _shallow(self, tmp_path: Path) -> Path:
        source = _history_tree(tmp_path / "source")
        shallow = tmp_path / "shallow"
        fx.git(tmp_path, "clone", "-q", "--depth", "1", "file://" + source.as_posix(),
               str(shallow))
        assert fx.git(shallow, "rev-parse", "--is-shallow-repository").stdout.strip() == b"true"
        return shallow

    @pytest.mark.parametrize("mode", ["--check-history", "--write-history"])
    def test_a_shallow_clone_cannot_run(self, tmp_path, mode):
        """Truncated history read as complete would drop provenance."""
        shallow = self._shallow(tmp_path)
        before = (shallow / fx.HISTORY_REL).read_bytes()
        proc = _run(shallow, mode)
        assert proc.returncode == 2, _out(proc)
        assert "shallow" in _out(proc).lower(), _out(proc)
        assert (shallow / fx.HISTORY_REL).read_bytes() == before

    def test_the_row_maps_a_shallow_clone_to_could_not_run(self, tmp_path):
        status, reason = _row_status(self._shallow(tmp_path))
        assert status == "could_not_run", reason

    def test_a_full_clone_of_the_same_history_is_judged(self, tmp_path):
        """SIBLING: the same tree, full history — a verdict, green."""
        source = _history_tree(tmp_path / "source")
        full = tmp_path / "full"
        fx.git(tmp_path, "clone", "-q", "file://" + source.as_posix(), str(full))
        assert _run(full, "--check-history").returncode == 0
        status, reason = _row_status(full)
        assert status == "green", reason
