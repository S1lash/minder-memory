"""INDEX.md leaves out the card of a person who was merged away or renamed."""

from __future__ import annotations

from pathlib import Path

import pytest

import render_index as r  # type: ignore

OLD, KEPT = "tarin-quil", "tarin-quill"


def _card(base: Path, rel: str, note_id: str, layer: str | None = None) -> None:
    path = base / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    extra = f"layer: {layer}\n" if layer else ""
    path.write_text(f"---\nid: {note_id}\ntitle: \"Card {note_id}\"\ncreated: 2026-01-01\nmodified: 2026-01-01\n"
                    f"domains:\n- work\n{extra}---\n\n# {note_id}\n\nText.\n", encoding="utf-8")


def _registry(base: Path, kind: str, old: str = OLD) -> None:
    path = base / "3_resources/people/PEOPLE.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    successor = KEPT if kind in ("merge", "rename") else f"{KEPT}, ruta-vale" if kind == "split" else ""
    path.write_text("# People\n\n## People\n\n| ID | Name | Role | Org | Profile | Mentions | Last |\n"
                    "|---|---|---|---|---|---|---|\n\n## Removed\n\n"
                    "| Old ID | Kind | Successor | Date | Reason |\n|---|---|---|---|---|\n"
                    f"| {old} | {kind} | {successor} | 2026-10-01 | said so |\n", encoding="utf-8")


def _rows(base: Path, note_id: str) -> int:
    return r.render_index(base).count(f"- [[{note_id}]]")


@pytest.mark.parametrize("kind", ["merge", "rename"])
@pytest.mark.parametrize("layer", ["person", None], ids=["layered", "older-profile"])
def test_the_card_of_a_retired_person_is_not_listed(tmp_path, kind, layer):
    _registry(tmp_path, kind)
    _card(tmp_path, f"4_archive/people/{OLD}.md", OLD, layer)
    _card(tmp_path, f"3_resources/people/{KEPT}.md", KEPT, "person")
    text = r.render_index(tmp_path)
    assert f"[[{OLD}]]" not in text
    assert f"- [[{KEPT}]]" in text
    assert "archive_count: 0" in text


@pytest.mark.parametrize("kind", ["void", "forget", "split", "reclassify"])
def test_a_card_retired_another_way_stays(tmp_path, kind):
    _registry(tmp_path, kind)
    _card(tmp_path, f"4_archive/people/{OLD}.md", OLD, "person")
    assert _rows(tmp_path, OLD) >= 1


def test_an_archived_person_nobody_retired_stays_beside_a_merged_one(tmp_path):
    _registry(tmp_path, "merge")
    _card(tmp_path, f"4_archive/people/{OLD}.md", OLD, "person")
    _card(tmp_path, "4_archive/people/ruta-vale.md", "ruta-vale", "person")
    assert _rows(tmp_path, "ruta-vale") >= 1
    assert _rows(tmp_path, OLD) == 0


def test_an_archived_knowledge_note_stays_even_under_a_retired_id(tmp_path):
    _registry(tmp_path, "merge")
    _card(tmp_path, f"4_archive/people/{OLD}.md", OLD, "person")
    _card(tmp_path, f"4_archive/{OLD}.md", OLD, "knowledge")
    text = r.render_index(tmp_path)
    assert "archive_count: 1" in text and f"- [[{OLD}]] — [archived]" in text
