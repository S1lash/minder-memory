#!/usr/bin/env python3
"""Tell the owner that a file a tick delivers carries a credential.

    <hits of `secret_rules.py scan`> | python3 scripts/scheduler/report_credentials.py

One standing question per path in CLARIFICATIONS.md, of type `credential-in-notes`;
the same path found again brings the same question up to date, and an owner who
answered `suppress-until` hears nothing about it before that day. Where the queue
cannot be kept that way (its module needs PyYAML, which a scheduler's machine may
lack) the same words become a line under `### Scheduler failures`, once while
they stand there.

The hits name rules and paths and no value, so neither does anything written here.
Nothing is held back: `stage.sh` delivers the file whatever stands in it.

Exit codes: 0, every hit is in the queue or already was; anything else, one is not.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
for _entry in (str(SCRIPT_DIR), str(ROOT / "scripts")):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import tick_state  # noqa: E402
from lib.portable import configure_stdin, configure_std_streams, write_bytes_atomic  # noqa: E402

TYPE = "credential-in-notes"
ADVICE = "revoke the key where it was issued, then remove it from the note"
FAILURES = "### Scheduler failures"


def hits(lines) -> dict:
    """path → the rules it breaks, in the order given."""
    found: dict = {}
    for line in lines:
        rule, tab, path = line.rstrip("\r\n").partition("\t")
        if tab and rule and path:
            found.setdefault(path, []).append(rule)
    return found


def _question(rules: list) -> str:
    return "\n".join([
        "**Source:** the credential scan of a scheduled run",
        "**Suggested action:** " + ADVICE,
        "**Confidence tier:** surfaced",
        "",
        "**Context:** The file named as the subject holds something of the shape of a credential: "
        + ", ".join(f"`{rule}`" for rule in rules) + ". It was delivered to your repository as it is, "
        "for holding it back could lose what else it says. The value is not repeated here.",
        "",
        f"**To resolve:** {ADVICE}. Removing it alone does not take it back: the history of the repository "
        "and every copy of it keep it. If it is no credential, or a dead one, say that the file may stay "
        "as it is.",
    ])


def _ask(base: Path, found: dict, now: datetime) -> None:
    sys.path.insert(0, str(base / "_system" / "scripts"))
    import standing_items  # noqa: PLC0415 — needs PyYAML
    for path, rules in found.items():
        standing_items.upsert(base, TYPE, path, _question(rules), now.strftime("%Y-%m-%d"))


def _note(base: Path, found: dict, now: datetime) -> None:
    queue = base / "_system" / "state" / "CLARIFICATIONS.md"
    text = queue.read_bytes() if queue.is_file() else b""
    lines = text.decode("utf-8", "replace").splitlines()
    standing = {line.partition(" ")[2].partition(" ")[2] for line in lines if line.startswith("- ")}
    asked = {after[len("**Subject:** "):].strip() for line, after in zip(lines, lines[1:])
             if line.strip() == f"**Type:** {TYPE}" and after.startswith("**Subject:** ")}
    new = []
    for path, rules in found.items():
        said = f"scheduler-stage: {TYPE}: {path} holds {', '.join(rules)} — {ADVICE}"
        if said not in standing and " ".join(path.split()) not in asked:
            new.append(f"- {now.strftime('%Y-%m-%dT%H:%MZ')} {said}\n")
    if not new:
        return
    if text and not text.endswith(b"\n"):
        text += b"\n"
    if FAILURES not in lines:
        text += f"\n{FAILURES}\n".encode("utf-8")
    queue.parent.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(queue, text + "".join(new).encode("utf-8"))


def main() -> int:
    found = hits(sys.stdin)
    if not found:
        return 0
    base, now = tick_state.base_dir(ROOT), datetime.now(timezone.utc)
    try:
        _ask(base, found, now)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 — whatever stands in the way, the words are written
        print(f"report_credentials: no standing question ({type(exc).__name__}); a line under "
              f"`{FAILURES}` instead", file=sys.stderr)
        _note(base, found, now)
    return 0


if __name__ == "__main__":
    configure_std_streams()
    configure_stdin()
    sys.exit(main())
