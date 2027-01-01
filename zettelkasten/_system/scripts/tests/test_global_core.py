"""What the global core may take for granted in a base.

The core is read in every session on the machine, in a base of any age. A file seeded from a
template belongs to the owner: a base may not hold it yet, or its owner removed it. A core text
that names such a file says "when it exists" in the same sentence; without that, a session takes
the missing file for a broken base.
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path
from typing import List, Set

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "scripts"))

from install.tables import GLOBAL_FILES  # noqa: E402
from lib.manifest import load_manifest, strip_template_suffix  # noqa: E402

GENERATED = "constitution-core.md"
CONDITION = re.compile(r"when (it|they) exists?\b")
SENTENCE_END = re.compile(r"(?<=[.!?;])\s+")


def seeded_names() -> Set[str]:
    """The live names of the files a base gets from a template. The core's own files are not
    among them: the installer wires those, so a session that reads the core has them."""
    names = {strip_template_suffix(entry.rsplit("/", 1)[-1]) for entry in load_manifest(REPO)["template"]
             if entry.startswith("zettelkasten/")}
    return names - {row.name for row in GLOBAL_FILES}


def taken_for_granted(text: str, seeded: Set[str]) -> List[str]:
    """Each sentence that names a seeded file and does not say it may be absent."""
    found = []
    for block in re.split(r"\n\s*\n|\n(?=\s*(?:[-*]|\d+\.) )", text):
        for sentence in SENTENCE_END.split(" ".join(block.split())):
            named = [name for name in sorted(seeded) if re.search(rf"(?<![\w.-]){re.escape(name)}(?!\w)", sentence)]
            if named and not CONDITION.search(sentence):
                found.append(f"{', '.join(named)}: {sentence}")
    return found


class SeededFileTests(unittest.TestCase):

    def test_the_core_says_of_every_seeded_file_that_it_may_be_absent(self):
        seeded = seeded_names()
        self.assertIn("SOUL.md", seeded)
        for row in GLOBAL_FILES:
            if row.name == GENERATED:
                continue
            # A rule the installer renders is judged by its source.
            source = REPO / row.source.replace("/built/", "/")
            with self.subTest(file=row.name):
                self.assertEqual(taken_for_granted(source.read_text(encoding="utf-8"), seeded), [])

    def test_a_seeded_file_named_as_if_every_base_held_it_is_found(self):
        for text in ("Read `_system/SOUL.md` first.",
                     "When it exists, read the playbook. Then read\n`_system/SOUL.md → Identity`.",
                     "- the playbook, when it exists\n- `_system/SOUL.md`"):
            with self.subTest(text=text):
                self.assertEqual(len(taken_for_granted(text, {"SOUL.md"})), 1)

    def test_the_condition_a_folder_and_an_engine_file_are_accepted(self):
        for text in ("Their principles and, when it exists,\n`_system/SOUL.md → Identity` win.",
                     "Hubs are in `5_meta/mocs/`.",
                     "The skill is `integrations/skills/minder-mem-search/SKILL.md`."):
            with self.subTest(text=text):
                self.assertEqual(taken_for_granted(text, {"SOUL.md"}), [])


if __name__ == "__main__":
    unittest.main()
