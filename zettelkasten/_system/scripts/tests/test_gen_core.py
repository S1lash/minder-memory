"""Tests for gen_constitution_core.py.

The view Claude Code reads carries every scope: `applies_to` alone selects.
The text for Codex holds the same principles: `sensitive` keeps one from other
people, not from the owner's own agents.
"""

from __future__ import annotations

import contextlib
import io
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests._fixture import (  # type: ignore
    VALID_NOTE,
    VALID_PERSONAL_NOTE,
    VALID_PLACEHOLDER_CORE,
    VALID_SENSITIVE_NOTE,
    clear_minder_memory_env,
    make_fixture,
)
import gen_constitution_core as g  # type: ignore


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _promote_to_core(note_text: str) -> str:
    return note_text.replace("core: false", "core: true")


class GenCoreTests(unittest.TestCase):
    def test_all_scopes_included_when_core(self):
        """All three scopes appear in the core view when marked core=true."""
        with tempfile.TemporaryDirectory() as tmp:
            fx = make_fixture(Path(tmp))
            fx.write_principle("axiom/identity/001.md", VALID_NOTE)  # shared core
            personal_core = _promote_to_core(VALID_PERSONAL_NOTE)
            fx.write_principle("principle/tech/001.md", personal_core)
            sensitive_core = _promote_to_core(VALID_SENSITIVE_NOTE).replace(
                "applies_to: [life-advice]",
                "applies_to: [claude-code, life-advice]",
            )
            fx.write_principle("rule/health/001.md", sensitive_core)
            out = fx.base / "core.md"
            rc = g.main(["--output", str(out)])
            self.assertEqual(rc, 0)
            text = _read(out)
            self.assertIn("axiom-identity-001", text)
            self.assertIn("principle-tech-001", text)
            self.assertIn("rule-health-001", text)
        clear_minder_memory_env()

    def test_applies_to_claude_code_filter(self):
        """Principles whose applies_to does NOT include claude-code must not
        land in the harness view — this is a consumer filter, not a scope
        filter."""
        with tempfile.TemporaryDirectory() as tmp:
            fx = make_fixture(Path(tmp))
            # Core principle but applies_to excludes claude-code
            sensitive_core = _promote_to_core(VALID_SENSITIVE_NOTE)
            # Keep applies_to as [life-advice] — no claude-code
            fx.write_principle("rule/health/001.md", sensitive_core)
            out = fx.base / "core.md"
            rc = g.main(["--output", str(out)])
            self.assertEqual(rc, 0)
            text = _read(out)
            self.assertNotIn("rule-health-001", text)
        clear_minder_memory_env()

    def test_placeholder_core_excluded(self):
        """Placeholder notes never ship (invariant #18)."""
        with tempfile.TemporaryDirectory() as tmp:
            fx = make_fixture(Path(tmp))
            fx.write_principle("axiom/meta/001.md", VALID_PLACEHOLDER_CORE)
            out = fx.base / "core.md"
            rc = g.main(["--output", str(out)])
            self.assertEqual(rc, 0)
            self.assertNotIn("axiom-meta-001", _read(out))
        clear_minder_memory_env()

    def test_advisory_length_warns_but_does_not_fail(self):
        """Over-advisory output must still ship (content never truncated)."""
        with tempfile.TemporaryDirectory() as tmp:
            fx = make_fixture(Path(tmp))
            fx.write_principle("axiom/identity/001.md", VALID_NOTE)
            out = fx.base / "core.md"
            rc = g.main([
                "--output", str(out),
                "--advisory-lines", "1",
            ])
            self.assertEqual(rc, 0)
            self.assertTrue(out.exists())
            self.assertIn("NOTE: view exceeds advisory", _read(out))
            self.assertIn("Leave the place clearer", _read(out))
        clear_minder_memory_env()

    def test_default_output_is_single_file(self):
        """Single constitution-core.md, no context suffix."""
        with tempfile.TemporaryDirectory() as tmp:
            fx = make_fixture(Path(tmp))
            fx.write_principle("axiom/identity/001.md", VALID_NOTE)
            rc = g.main([])
            self.assertEqual(rc, 0)
            self.assertTrue((fx.system / "views" / "constitution-core.md").exists())
        clear_minder_memory_env()


def _core_note(num: int, scope: str, applies_to: str, status: str = "active",
               core: str = "true") -> str:
    """A complete principle whose id says which case it is."""
    return (VALID_NOTE
            .replace("axiom-identity-001", f"axiom-identity-{num:03d}")
            .replace("scope: shared", f"scope: {scope}")
            .replace("applies_to: [claude-code, minder-memory]",
                     f"applies_to: {applies_to}")
            .replace("status: active", f"status: {status}")
            .replace("core: true", f"core: {core}"))


CLAUDE_VIEW = """\
# Constitution core (auto-generated — do not edit)

<!-- Generated: 2026-01-01T00:00:00Z -->
<!-- Source: 0_constitution/ where core=true, status!=placeholder, \
applies_to includes claude-code, scope in ['personal', 'sensitive', 'shared'] -->

## `axiom-identity-001` — Leave the place clearer than you found it
Leave every shared surface at least as clear as you found it.
*type: axiom · domain: identity · tier: 1 · scope: shared*

## `axiom-identity-002` — Leave the place clearer than you found it
Leave every shared surface at least as clear as you found it.
*type: axiom · domain: identity · tier: 1 · scope: sensitive*

---

For the full tree — including non-core tier-1 principles, rules, and \
trade-off resolution — invoke `minder:mem:check-decision`.
"""


class CodexSelectionTests(unittest.TestCase):
    """The text Codex gets: Claude Code's principles, without its comments."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(clear_minder_memory_env)
        self.fx = make_fixture(Path(tmp.name))

    def write(self, num: int, *args, **kwargs) -> Path:
        return self.fx.write_principle(f"axiom/identity/{num:03d}.md",
                                       _core_note(num, *args, **kwargs))

    def run_main(self, *argv: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            try:
                rc = g.main(list(argv))
            except SystemExit as exc:
                rc = exc.code
        return rc, out.getvalue()

    def codex(self) -> str:
        rc, text = self.run_main("--consumer", "codex", "--dry-run")
        self.assertEqual(rc, 0)
        return text

    def test_it_gets_the_principles_claude_code_gets_of_every_scope(self):
        cases = [(scope, listed) for scope in ("shared", "personal", "sensitive")
                 for listed in ("[claude-code]", "[]", "[minder-memory, life-advice]")]
        for num, (scope, listed) in enumerate(cases, 1):
            self.write(num, scope, listed)
        self.write(10, "shared", "[claude-code]", core="false")
        self.write(11, "sensitive", "[claude-code]", status="archived")
        self.write(12, "sensitive", "[claude-code]", status="placeholder")
        ids = re.compile(r"axiom-identity-\d{3}")
        given = ids.findall(self.codex())
        self.assertEqual(given, ids.findall(self.run_main("--dry-run")[1]))
        self.assertEqual(given, [f"axiom-identity-{num:03d}" for num, (_, listed)
                                 in enumerate(cases, 1) if "life" not in listed])

    def test_an_empty_selection_says_so(self):
        self.write(1, "sensitive", "[life-advice]")
        text = self.codex()
        self.assertIn("No core principles active", text)
        self.assertNotIn("axiom-identity-001", text)

    def test_codex_text_is_the_same_on_every_run_and_names_the_skill(self):
        self.write(1, "shared", "[claude-code]")
        with mock.patch.object(g, "now_iso_utc", return_value="first"):
            first = self.codex()
        with mock.patch.object(g, "now_iso_utc", return_value="second"):
            second = self.codex()
        self.assertEqual(first, second)
        self.assertNotIn("<!--", first)
        self.assertIn("`minder:mem:check-decision`", first)
        self.assertNotIn("`/check-decision`", first)

    def test_codex_is_only_printed_never_written(self):
        """Claude Code's file has one writer and one shape."""
        self.write(1, "shared", "[claude-code]")
        view = self.fx.system / "views" / "constitution-core.md"
        self.assertEqual(self.run_main()[0], 0)
        before = view.read_bytes()
        for argv in (("--consumer", "codex"),
                     ("--consumer", "codex", "--output", str(view)),
                     ("--consumer", "codex", "--dry-run", "--output", str(view))):
            with self.subTest(argv=argv):
                rc, _ = self.run_main(*argv)
                self.assertEqual(rc, 2)
                self.assertEqual(view.read_bytes(), before)
        self.codex()
        self.assertEqual(view.read_bytes(), before)

    def test_claude_view_keeps_every_byte_and_no_tag_is_rewritten(self):
        notes = [self.write(1, "shared", "[claude-code]"),
                 self.write(2, "sensitive", "[claude-code]"),
                 self.write(3, "shared", "[life-advice]")]
        before = [n.read_bytes() for n in notes]
        with mock.patch.object(g, "now_iso_utc",
                               return_value="2026-01-01T00:00:00Z"):
            self.assertEqual(self.run_main("--dry-run"), (0, CLAUDE_VIEW))
            self.assertEqual(
                self.run_main("--consumer", "claude-code", "--dry-run"),
                (0, CLAUDE_VIEW))
            self.codex()
        self.assertEqual([n.read_bytes() for n in notes], before)


if __name__ == "__main__":
    unittest.main()
