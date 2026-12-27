"""`Mentions` and `Last` (SDD §13) through `people_core.py recount`.

The core runs as a real command in a subprocess against a synthetic base in a
`TemporaryDirectory`. Every name is invented.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import tests._fixture  # noqa: F401  (puts scripts/ on sys.path)

SCRIPTS = Path(__file__).resolve().parents[1]
CORE = SCRIPTS / "people_core.py"
REG = "3_resources/people/PEOPLE.md"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def run_core(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CORE), *args, "--root", str(root)],
                          capture_output=True, text=True, encoding="utf-8")


def core(root: Path, *args: str) -> tuple[int, dict]:
    proc = run_core(root, *args)
    out = proc.stdout.strip()
    return proc.returncode, (json.loads(out) if out else {})


def registry(tier: bool = False) -> str:
    tier_head = " Tier |" if tier else ""
    tier_sep = "---|" if tier else ""
    tier_cell = " 2 |" if tier else ""
    return f"""# People Registry

## Owner

| ID | Name | Role | Profile |
|---|---|---|---|
| ivan-owner-example | Ivan Owner | owner | [[ivan-owner-example]] |

## People

| ID | Name | Role | Org | Profile |{tier_head} Mentions | Last |
|---|---|---|---|---|{tier_sep}---|---|
| anna-quiet-example | Анна Тихая |  |  | [[anna-quiet-example]] |{tier_cell} 9 | 2020-01-01 |
| boris-busy-example | Борис Занятой |  |  | [[boris-busy-example]] |{tier_cell} 0 |  |
| alla-busy-example | Алла Занятая |  |  | [[alla-busy-example]] |{tier_cell} 0 |  |

## Profile Template

```markdown
## People

| ID | Name | Role | Org | Profile |{tier_head} Mentions | Last |
|---|---|---|---|---|{tier_sep}---|---|
| template-row | Шаблон |  |  |  |{tier_cell} 7 | 1999-01-01 |
```

## Stale People

| ID | Name | Role | Org | Profile |{tier_head} Mentions | Last | Reason |
|---|---|---|---|---|{tier_sep}---|---|---|
| zoya-stale-example | Зоя Давняя |  |  | [[zoya-stale-example]] |{tier_cell} 3 | 2021-01-01 | left |
"""


def note(root: Path, name: str, created: str, people: list[str], layer: str = "record") -> None:
    items = "".join(f"  - {p}\n" for p in people)
    folder = "_records/meetings" if layer == "record" else "2_areas/work"
    _write(root / f"{folder}/{name}.md",
           f"---\nid: {name}\nlayer: {layer}\ncreated: {created}\npeople:\n{items}---\n\nx\n")


def base(tmp: str, tier: bool = False) -> Path:
    root = Path(tmp)
    _write(root / REG, registry(tier))
    note(root, "20260901-a", "2026-09-01", ["boris-busy-example", "alla-busy-example"])
    note(root, "20260905-b", "2026-09-05", ["boris-busy-example", "ivan-owner-example"])
    note(root, "20260903-c", "2026-09-03", ["alla-busy-example", "zoya-stale-example"], layer="knowledge")
    _write(root / "3_resources/people/boris-busy-example.md",
           "---\nid: boris-busy-example\npeople:\n  - anna-quiet-example\n---\n")   # profiles never count
    _write(root / "_sources/.lint.lock", "")
    return root


def rows(root: Path, section: str) -> list[str]:
    text = (root / REG).read_text(encoding="utf-8").split("\n")
    start = text.index(section)
    out = []
    for line in text[start + 1:]:
        if line.startswith("## "):
            break
        if line.startswith("| ") and not line.startswith("| ID"):
            out.append(line)
    return out


class RecountTests(unittest.TestCase):
    def test_counts_last_and_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp)
            code, out = core(root, "recount", "--lock", "lint")
            self.assertEqual(code, 0, out)
            self.assertEqual(rows(root, "## People"), [
                "| alla-busy-example | Алла Занятая |  |  | [[alla-busy-example]] | 2 | 2026-09-03 |",
                "| boris-busy-example | Борис Занятой |  |  | [[boris-busy-example]] | 2 | 2026-09-05 |",
                "| anna-quiet-example | Анна Тихая |  |  | [[anna-quiet-example]] | 0 |  |",
            ])
            self.assertEqual(sorted(out["changed"]),
                             ["alla-busy-example", "anna-quiet-example", "boris-busy-example",
                              "zoya-stale-example"])

    def test_escaped_pipe_stays_in_its_cell(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp)
            _write(root / REG, registry().replace("| Анна Тихая |", "| Анна \\| Тихая |"))
            code, out = core(root, "recount", "--lock", "lint")
            self.assertEqual(code, 0, out)
            self.assertIn("| anna-quiet-example | Анна \\| Тихая |  |  | [[anna-quiet-example]] | 0 |  |",
                          rows(root, "## People"))

    def test_stale_people_counted_not_reordered(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp)
            core(root, "recount", "--lock", "lint")
            self.assertEqual(rows(root, "## Stale People"), [
                "| zoya-stale-example | Зоя Давняя |  |  | [[zoya-stale-example]] | 1 | 2026-09-03 | left |",
            ])

    def test_registry_sections_skip_fenced_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp)
            self.assertEqual(core(root, "recount", "--lock", "lint")[0], 0)
            self.assertIn("| template-row | Шаблон |  |  |  | 7 | 1999-01-01 |",
                          (root / REG).read_text(encoding="utf-8"))

    def test_owner_row_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp)
            self.assertEqual(core(root, "recount", "--lock", "lint")[0], 0)
            self.assertIn("| ivan-owner-example | Ivan Owner | owner | [[ivan-owner-example]] |",
                          (root / REG).read_text(encoding="utf-8"))

    def test_table_with_tier_column(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp, tier=True)
            code, _ = core(root, "recount", "--lock", "lint")
            self.assertEqual(code, 0)
            self.assertEqual(rows(root, "## People")[0],
                             "| alla-busy-example | Алла Занятая |  |  | [[alla-busy-example]] | 2 | 2 | 2026-09-03 |")

    def test_idempotent_and_lf(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp)
            core(root, "recount", "--lock", "lint")
            first = (root / REG).read_bytes()
            code, out = core(root, "recount", "--lock", "lint")
            self.assertEqual((code, out["changed"]), (0, []))
            self.assertEqual((root / REG).read_bytes(), first)
            self.assertNotIn(b"\r", first)

    def test_core_requires_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp)
            (root / "_sources/.lint.lock").unlink()
            before = (root / REG).read_bytes()
            code, out = core(root, "recount", "--lock", "lint")
            self.assertEqual(code, 3)
            self.assertEqual(out["error"], "E_LOCK_NOT_HELD")
            self.assertEqual((root / REG).read_bytes(), before)

    def test_lock_of_another_skill_is_not_enough(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp)
            code, out = core(root, "recount", "--lock", "process")
            self.assertEqual((code, out["error"]), (3, "E_LOCK_NOT_HELD"))

    def test_bad_arguments_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp)
            proc = run_core(root, "recount", "--lock", "maintain")
            self.assertEqual(proc.returncode, 2)
            self.assertIn("invalid choice", proc.stderr)


if __name__ == "__main__":
    unittest.main()
