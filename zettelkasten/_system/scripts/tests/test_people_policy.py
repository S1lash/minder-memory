"""The owner's people automation policy (SDD §5.10). Every value is invented."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import tests._fixture  # noqa: F401  (puts scripts/ on sys.path)
import people_lib as pl  # type: ignore


def _policy(text: str | None):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        if text is not None:
            path = root / "_system" / "state" / "insights-config.yaml"
            path.parent.mkdir(parents=True)
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
        return pl.load_policy(root)


DEFAULTS = {"create": "auto", "attach_context": "journal",
            "historical": "recurring", "queue_open_max": 50}


def with_defaults(**over):
    return dict(DEFAULTS, **over)


class PolicyTests(unittest.TestCase):
    def test_no_file_is_default(self):
        self.assertEqual(_policy(None), (DEFAULTS, []))

    def test_no_section_or_key_is_default(self):
        self.assertEqual(_policy("classes: {}\n"), (DEFAULTS, []))
        self.assertEqual(_policy("people:\n  create: journal\n"),
                         (with_defaults(create="journal"), []))

    def test_valid_values(self):
        policy, invalid = _policy("people:\n  create: journal\n  attach_context: auto\n")
        self.assertEqual(policy, with_defaults(create="journal", attach_context="auto"))
        self.assertEqual(invalid, [])

    def test_policy_invalid_value_defaults(self):
        policy, invalid = _policy("people:\n  create: sometimes\n  attach_context: auto\n")
        self.assertEqual(policy, with_defaults(attach_context="auto"))
        self.assertEqual(len(invalid), 1)
        self.assertIn("people.create", invalid[0])

    def test_section_not_a_mapping(self):
        policy, invalid = _policy("people: auto\n")
        self.assertEqual(policy, DEFAULTS)
        self.assertEqual(len(invalid), 1)

    def test_unreadable_yaml(self):
        policy, invalid = _policy("people: [unclosed\n")
        self.assertEqual(policy, DEFAULTS)
        self.assertEqual(len(invalid), 1)

    def test_other_sections_are_ignored(self):
        text = "classes:\n  wikilink_add: never-auto\npeople:\n  attach_context: auto\n"
        self.assertEqual(_policy(text), (with_defaults(attach_context="auto"), []))


class HistoryPolicyTests(unittest.TestCase):
    """The two keys that decide how much of the history is asked about at once."""

    def test_valid_values(self):
        policy, invalid = _policy("people:\n  historical: all\n  queue_open_max: 10\n")
        self.assertEqual((policy["historical"], policy["queue_open_max"]), ("all", 10))
        self.assertEqual(invalid, [])

    def test_unknown_historical_is_the_default_and_reported(self):
        policy, invalid = _policy("people:\n  historical: sometimes\n")
        self.assertEqual(policy["historical"], "recurring")
        self.assertEqual(len(invalid), 1)

    def test_a_threshold_that_is_not_a_positive_integer_is_refused(self):
        for value in ("many", "0", "-5", "true"):
            policy, invalid = _policy(f"people:\n  queue_open_max: {value}\n")
            self.assertEqual(policy["queue_open_max"], 50, value)
            self.assertEqual(len(invalid), 1, value)


if __name__ == "__main__":
    unittest.main()
