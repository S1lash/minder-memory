"""The shape `queue-plan` returns is named the same in the code and in the docs.

What this catches: a key the code returns that no document names, and a key a
document promises that the code does not return. The lint model reads its SKILL
and the SDD, not the source, so a renamed key leaves it reading an absent field
and reporting a number it invented.

What it does NOT catch: whether the prose around the shape is true. Nothing here
compares the described order, threshold or unit against the code — a document
may name every key correctly and still describe the wrong behaviour. That class
has no detector; it lives on the author.
"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

import tests._fixture  # noqa: F401  (puts scripts/ on sys.path)
from tests._people_core_fixture import PeopleBase  # type: ignore

_REPO = Path(__file__).resolve().parents[4]
_SKILL = _REPO / "integrations/claude-code/skills/minder-mem-lint/SKILL.md"
# `platform/` is the maintainer's design folder and does not ship.
_PLATFORM = _REPO / "platform"
_SDD = _PLATFORM / "people-lifecycle/SDD.md"
# DOTALL: a document may wrap the shape across lines, and a detector that a line
# break defeats reports «not written down» for text that is right there.
_SHAPE = re.compile(r'\{"render".*?\}', re.S)
_KEY = re.compile(r'"([a-z_]+)"\s*:')


def documented_keys(text: str) -> list[set]:
    return [set(_KEY.findall(shape)) for shape in _SHAPE.findall(text)]


class QueuePlanShapeParityTests(unittest.TestCase):
    def code_keys(self) -> set:
        with tempfile.TemporaryDirectory() as tmp:
            base = PeopleBase(tmp)
            code, out = base.core("queue-plan")
            self.assertEqual(code, 0, out)
            return set(out)

    def assert_names_the_keys(self, label: str, path: Path) -> None:
        keys = self.code_keys()
        shapes = documented_keys(path.read_text(encoding="utf-8"))
        self.assertTrue(shapes, f"{label}: the returned shape of queue-plan is not written down")
        for shape in shapes:
            self.assertEqual(shape - {"policy"}, keys - {"policy"},
                             f"{label}: documents {sorted(shape)}, code returns {sorted(keys)}")

    def test_the_lint_skill_names_the_keys_the_code_returns(self):
        self.assert_names_the_keys("lint SKILL", _SKILL)

    @unittest.skipUnless(_PLATFORM.is_dir(), "platform/ is not part of a released copy")
    def test_the_design_document_names_the_keys_the_code_returns(self):
        self.assert_names_the_keys("SDD §9.2", _SDD)

    def test_the_shape_is_valid_json_in_the_code(self):
        # guards the test itself: a changed command output must stay a JSON object
        with tempfile.TemporaryDirectory() as tmp:
            base = PeopleBase(tmp)
            code, out = base.core("queue-plan")
            self.assertEqual((code, isinstance(out, dict)), (0, True))
            json.dumps(out)


if __name__ == "__main__":
    unittest.main()
