"""Every type of question a program or a skill raises has its row in the table of types.

A small tree with one producer of each kind and a complete table. Each test takes a row
away, or adds a producer, and asks whether the check notices.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]
S = "zettelkasten/_system/scripts"
TABLE = "zettelkasten/_system/docs/clarifications.md"

FILES = {
    ".engine-manifest.yml": "version: 1\nengine:\n  - scripts/\ntemplate: []\nexclude: []\nretired: []\n",
    f"{S}/lint_scans_publish.py": (
        'AGGREGATES = {\n    "type-aggregate": (("A.1",), "x", "y"),\n}\n'
        'AGGREGATES.update({\n    "type-aggregate-late": (("A.2",), "x", "y"),\n})\n'
        'SINGLE_FINDINGS = {\n    "type-single": ("x", "y"),\n}\n'),
    f"{S}/lint_scans_state.py": (
        'NAMED = "type-finding-named"\n\n\ndef scan(run):\n'
        '    run.finding("G.1", "type-finding", "subject", "detail")\n'
        '    run.finding("G.2", NAMED, "subject", "detail")\n'),
    f"{S}/lint_scans_rules.py": (
        'DRIFT = "type-ask-named"\n\n\ndef scan(run):\n'
        '    run.ask("F.1", "name", "Is it so?", [], cls="type-ask", subject="x")\n'
        '    run.ask("F.2", "name", "Is it so?", [], cls=DRIFT, subject="x")\n'),
    f"{S}/lint_scans_notes.py": (
        'BEHIND = "type-weigh-named"\n\n\ndef scan(run, notes):\n'
        '    run.weigh("D.1", [dict(name=n, ask="Same?", refs=[n], cls="type-weigh", subject=n) for n in notes])\n'
        '    offered = []\n    for n in notes:\n'
        '        offered.append(dict(name=n, ask="Behind?", refs=[n], cls=BEHIND, subject=n))\n'
        '    run.weigh("D.4", offered)\n'),
    f"{S}/people_core.py": 'CLUSTER_TYPE = "type-cluster"\n',
    f"{S}/repeated_uploads.py": (
        'import standing_items\n\nQUESTION = "type-upsert-named"\n\n\ndef say(base, today):\n'
        '    standing_items.upsert(base, QUESTION, "subject", "body", today)\n'
        '    standing_items.upsert(base, "type-upsert", "subject", "body", today)\n'),
    "scripts/scheduler/run_steps.py": 'QUESTION_TYPE = "type-step"\n',
}
SKILL = "# A skill\n\nWrite this:\n\n```markdown\n### {date} — a title\n\n**Type:** type-skill\n**Subject:** x\n```\n"
TYPES = ("type-aggregate", "type-aggregate-late", "type-single", "type-finding", "type-finding-named", "type-ask",
         "type-ask-named", "type-weigh", "type-weigh-named", "type-cluster", "type-upsert-named", "type-upsert",
         "type-step", "type-skill")


def table(*types: str) -> str:
    rows = "".join(f"| `{name}` | a program | something is off | light, 5 | an answer |\n" for name in types)
    return ("# Clarifications\n\n## Format\n\nWords.\n\n## Types\n\n"
            f"| Type | Raised by | Meaning | Weight and round | What ends it |\n|---|---|---|---|---|\n{rows}\n"
            "## Answers\n\nWords.\n")


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def skill(root: Path, text: str) -> None:
    # Where skills are written, and the name they are found under.
    for folder in ("integrations/skills", ".claude/skills"):
        write(root, f"{folder}/minder-mem-one/SKILL.md", text)


@pytest.fixture
def tree(tmp_path) -> Path:
    root = tmp_path / "tree"
    for rel, text in FILES.items():
        write(root, rel, text)
    skill(root, SKILL)
    write(root, TABLE, table(*TYPES))
    return root


def check(root: Path) -> tuple:
    for args in (("init", "-q"), ("add", "-A")):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
    res = subprocess.run([sys.executable, str(REPO / "scripts/check_registries.py"), "--root", str(root), "--rule",
                          "registry-completeness"], capture_output=True, text=True, encoding="utf-8")
    assert "invalid choice" not in res.stderr, "missing feature: --rule registry-completeness"
    return res.returncode, res.stdout + res.stderr


def test_a_complete_table_is_green(tree):
    code, said = check(tree)
    assert code == 0, said


@pytest.mark.parametrize("missing", TYPES)
def test_a_type_without_its_row_is_red_on_every_route(tree, missing):
    write(tree, TABLE, table(*(t for t in TYPES if t != missing)))
    code, said = check(tree)
    assert code == 1 and missing in said, said


def test_a_type_only_named_in_the_text_has_no_row(tree):
    text = table(*(t for t in TYPES if t != "type-step"))
    write(tree, TABLE, text.replace("## Answers\n", "## Answers\n\n| `type-step` | is described elsewhere |\n"))
    code, said = check(tree)
    assert code == 1 and "type-step" in said, said


def test_two_meanings_of_one_type_are_two_rows(tree):
    write(tree, TABLE, table(*TYPES, "type-single"))
    code, said = check(tree)
    assert code == 0, said


def test_a_row_for_a_type_of_old_questions_is_no_error(tree):
    write(tree, TABLE, table(*TYPES, "type-of-years-ago"))
    code, said = check(tree)
    assert code == 0, said


def test_what_cannot_be_worked_out_is_listed_and_not_refused(tree):
    path = f"{S}/lint_scans_state.py"
    write(tree, path, FILES[path] + '\n\ndef many(run, found):\n    for made_up_here, subject in found:\n'
                                    '        run.finding("G.9", made_up_here, subject, "detail")\n')
    code, said = check(tree)
    assert code == 0, said
    assert "lint_scans_state.py" in said and "made_up_here" in said


def test_a_placeholder_of_a_skill_is_no_type(tree):
    skill(tree, SKILL + "\n**Type:** {reason-code}\n\n- `**Type:**` — one of the codes below\n")
    code, said = check(tree)
    assert code == 0, said


def test_an_invented_type_in_an_old_queue_is_no_error(tree):
    write(tree, "zettelkasten/_system/state/CLARIFICATIONS.md",
          "# Clarifications\n\n## Open Items\n\n### 2026-01-02 — x\n\n**Type:** somebody-made-this-up\n**Subject:** x\n")
    code, said = check(tree)
    assert code == 0, said


def test_without_the_table_nothing_can_be_said(tree):
    shutil.move(str(tree / TABLE), str(tree / "elsewhere.md"))
    code, said = check(tree)
    assert code == 2, said
