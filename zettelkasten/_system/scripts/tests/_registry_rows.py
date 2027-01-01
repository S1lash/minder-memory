"""Fixture rows for the invariant registry (`scripts/lib/invariants.py`).

A test registry is built by DERIVING rows from the real ones (`dataclasses.replace`
or a namedtuple's `_replace`), never by naming a constructor: the spec fixes the
fields a row has (PRE-FLIGHT PR1-D1) — `id`, `title`, `status`, `pr`, `scope`,
`run`, `red_test`, `release_phase`, `fast` for an invariant; `id`, `subject`,
`status`, `pr`, `provider` for a print — and leaves the row type to the
implementation. A test installs its rows by replacing `invariants.INVARIANTS` /
`invariants.PRINTS`, which `verify` and `release_engine` read at call time.

`Result(status, reason, details)` is the adapter protocol: `status` is one of
`green`, `red`, `could_not_run`; `reason` is required for the last two.
"""

from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
SCRIPTS = REPO_ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

GREEN, RED, COULD_NOT_RUN = "green", "red", "could_not_run"


def invariants():
    from lib import invariants as inv  # the module under test; ImportError until it exists

    return inv


def status_of(result) -> str:
    status = getattr(result, "status")
    return str(getattr(status, "value", status))


def result(status: str, reason: str | None = None, details: str = ""):
    return invariants().Result(status=status, reason=reason, details=details)


def _derive(base, fields: dict):
    if dataclasses.is_dataclass(base) and not isinstance(base, type):
        return dataclasses.replace(base, **fields)
    if hasattr(base, "_replace"):
        return base._replace(**fields)
    raise AssertionError(
        f"registry rows must be derivable by replace (dataclass or namedtuple), got {type(base)!r}")


def _template_invariant():
    for row in invariants().INVARIANTS:
        if getattr(row, "kind", "invariant") != "elsewhere" and callable(getattr(row, "run", None)):
            return row
    raise AssertionError("the registry holds no runnable row to derive fixture rows from")


def invariant(row_id: str, outcome=None, *, status: str = "active", pr: int = 1,
              scope: str = "both", fast: bool = True, release_phase: str = "none",
              red_test: str | None = None, calls: list | None = None):
    """A fixture invariant whose adapter returns `outcome` and records each call's root.

    `outcome` is a status string, a `(status, reason)` pair, an exception
    instance to raise, or a callable taking the root.
    """

    def run(root=None, *args, **kwargs):
        if calls is not None:
            calls.append((row_id, root))
        if isinstance(outcome, BaseException):
            raise outcome
        if callable(outcome):
            return outcome(root)
        if isinstance(outcome, tuple):
            return result(outcome[0], outcome[1])
        reason = None if outcome == GREEN else f"{row_id} planted {outcome}"
        return result(outcome, reason)

    return _derive(_template_invariant(), {
        "id": row_id,
        "title": f"fixture {row_id}",
        "status": status,
        "pr": pr,
        "scope": scope,
        "run": run if status == "active" or outcome is not None else None,
        "red_test": red_test or f"tests/test_verify_red.py::test_{row_id.replace('-', '_')}",
        "release_phase": release_phase,
        "fast": fast,
    })


def print_row(row_id: str, provider=None, *, status: str = "active", pr: int = 1,
              subject: str = "fixture subject"):
    prints = list(invariants().PRINTS)
    if not prints:
        raise AssertionError("the registry holds no print row to derive fixture prints from")
    return _derive(prints[0], {
        "id": row_id,
        "subject": subject,
        "status": status,
        "pr": pr,
        "provider": provider,
    })


def install(monkeypatch, rows, prints=()) -> None:
    inv = invariants()

    def _same_shape(original, new):
        return type(original)(new) if isinstance(original, (list, tuple)) else list(new)

    monkeypatch.setattr(inv, "INVARIANTS", _same_shape(inv.INVARIANTS, rows))
    if prints is not None:  # None keeps the real prints (e.g. the `--local` ones)
        monkeypatch.setattr(inv, "PRINTS", _same_shape(inv.PRINTS, prints))
