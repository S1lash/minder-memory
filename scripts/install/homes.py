"""The homes of one machine together: one clone wires each program that is there, and the state of
the whole is the worst of theirs. One home that is refused or fails does not stop the other."""

from pathlib import Path
from typing import Any, Dict, List, Mapping

from .claude_code import ClaudeCode
from .codex import Codex
from .machine import Machine, Options, Say

NOT_ASKED = ("absent", "declined", "unanswered")


def of(clone: Path, env: Mapping[str, str], say: Say) -> List[Machine]:
    claude, codex = ClaudeCode(clone, env, say), Codex(clone, env, say)
    claude.beside, codex.beside = codex, claude
    return [claude, codex]


def check(machines: List[Machine], options: Options) -> Dict[str, Any]:
    """`schema` is 1 for as long as keys are only added: programs of other owners read this."""
    found = {machine.ID: machine.check(options) for machine in machines}
    asked = [one for one in found.values() if one["status"] not in NOT_ASKED]
    ours = [one for one in asked if one["status"] != "skipped"]
    statuses = [one["status"] for one in ours]
    status = "skipped" if asked and not ours else \
        next((worst for worst in ("refused", "stale") if worst in statuses), "ok")
    claude = machines[0]
    need = claude.need()
    return {
        "schema": 1, "status": status, "runtimes": found,
        "entry": {"state": claude.entry_copy(), "reason": need.reason, "ancestors": [
            {"path": str(item.path), "effect": item.effect} for item in need.found]},
        "actions": list(dict.fromkeys(
            action for one in (ours or asked) for action in one["actions"])),
    }
