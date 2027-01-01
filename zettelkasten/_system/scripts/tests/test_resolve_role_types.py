"""The resolve skill's type table lists the types the roles runner raises."""

from __future__ import annotations

from pathlib import Path

import roles_run  # type: ignore

import tests._fixture  # type: ignore # noqa: F401

_TYPES = Path(__file__).resolve().parents[2] / "docs/clarifications.md"


def test_the_type_table_lists_both_role_types():
    text = _TYPES.read_text(encoding="utf-8")
    table = text.split("## Types", 1)[1]
    rows = "\n".join(line for line in table.splitlines() if line.startswith("|"))
    assert "`person-cluster`" in rows, "the table is where it was"
    for kind in roles_run.REPEATED.values():
        assert f"`{kind}`" in rows, kind
