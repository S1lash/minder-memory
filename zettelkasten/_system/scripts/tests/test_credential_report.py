"""A credential in the notes: the tick delivers the file and tells the owner.

Holding the file back could lose a recording, so nothing is held. What must be true is
that the owner hears of it once, by path and rule, and that the value stands nowhere
but in the file it was written to: not in the question, not in what a command prints,
not in the message of the commit.
"""

from __future__ import annotations

import base64
import json
import os
import random
import string
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import standing_items  # noqa: E402

import _locks_fixture as lf  # noqa: E402
import run_steps_fixtures as rsf  # noqa: E402
import test_scheduler_finalize as tsf  # noqa: E402
from _locks_fixture import said  # noqa: E402
from run_steps_fixtures import _no_outer_session, _trees, make_clone  # noqa: E402,F401

TYPE = "credential-in-notes"
_RNG = random.SystemRandom()


def _rand(n: int, letters: str = string.ascii_letters + string.digits) -> str:
    return "".join(_RNG.choice(letters) for _ in range(n))


# Assembled here, so that this file carries nothing of a credential's shape.
TOKENS = {
    "anthropic-key": lambda: "sk-" + "ant-" + _rand(40),
    "github-token": lambda: "gh" + "p_" + _rand(36),
    "slack-token": lambda: "xox" + "b-" + _rand(24),
}


@pytest.fixture
def inst(make_clone, tmp_path):
    clone = lf.make_dead_quiet(make_clone(tmp_path))
    rsf.put_text(clone.base / "_system/state/log_process.md", "# Process log\n")
    clone.git("add", "-A")
    clone.git("commit", "-q", "-m", "a log")
    clone.git("push", "-q", "origin", "main")
    clone.open_tick()
    return clone


def _questions(inst) -> list:
    return [i for i in standing_items.items_of(inst.base) if i.type == TYPE and not i.resolved]


def _hidden(value: str, *texts: str) -> None:
    """Neither the value nor a recognisable piece of its random end."""
    tail = value[-20:]
    pieces = [tail[n:n + 10] for n in range(len(tail) - 9)]
    for text in texts:
        assert not [p for p in pieces if p in text], "the value is visible"


def _close(inst, **kw):
    res = inst.close(**kw)
    assert res.returncode == 0, said(res)
    return res


def _whole_queue(inst) -> str:
    return inst.queue.read_text(encoding="utf-8")


# --- a hit -----------------------------------------------------------------------------


@pytest.mark.parametrize("rule", sorted(TOKENS))
def test_a_key_in_a_new_file_is_reported_by_path_and_rule(inst, rule):
    value = TOKENS[rule]()
    rel = "_records/meetings/20261201-meeting-access.md"
    rsf.put_text(inst.base / rel, f"---\nid: access\n---\n\nThe key is {value}, for the beds.\n")
    res = _close(inst)
    (item,) = _questions(inst)
    assert item.subject.endswith(rel)
    body = "\n".join(item.lines)
    assert rule in body and "revoke" in body.lower()
    _hidden(value, said(res), _whole_queue(inst), inst.delivered_message())
    assert value in inst.delivered(rel), "the file was held back"
    assert TYPE in inst.delivered("_system/state/CLARIFICATIONS.md"), "the question travels later than its file"


def test_a_key_in_a_changed_log_is_reported(inst):
    value = TOKENS["slack-token"]()
    with open(inst.base / "_system/state/log_process.md", "a", encoding="utf-8", newline="\n") as handle:
        handle.write(f"\n- read the board with {value}\n")
    res = _close(inst)
    (item,) = _questions(inst)
    assert item.subject.endswith("_system/state/log_process.md")
    _hidden(value, said(res), _whole_queue(inst), inst.delivered_message())
    assert value in inst.delivered("_system/state/log_process.md")


def test_a_key_in_the_name_of_a_file_is_shown_without_the_key(inst):
    value = TOKENS["github-token"]()
    rel = f"_sources/processed/notes/the {value} note.md"
    rsf.put_text(inst.base / rel, "nothing inside\n")
    res = _close(inst)
    (item,) = _questions(inst)
    assert "_sources/processed/notes/" in item.subject and "note.md" in item.subject
    _hidden(value, said(res), _whole_queue(inst), inst.delivered_message())
    assert inst.delivered(rel) == "nothing inside\n"


def test_two_files_are_two_questions(inst):
    for name in ("one", "два"):
        rsf.put_text(inst.base / f"1_projects/{name}.md", f"{TOKENS['slack-token']()}\n")
    _close(inst)
    assert sorted(Path(i.subject).name for i in _questions(inst)) == ["one.md", "два.md"]


# --- the same file again ----------------------------------------------------------------------


def _again(inst, rel: str, line: str):
    with open(inst.base / rel, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(line)
    inst.open_tick()
    return _close(inst)


def test_a_file_that_comes_back_with_its_key_is_the_same_question(inst):
    rel = "1_projects/access.md"
    rsf.put_text(inst.base / rel, f"{TOKENS['slack-token']()}\n")
    _close(inst)
    _again(inst, rel, "one more line\n")
    assert len(_questions(inst)) == 1
    _again(inst, rel, f"{TOKENS['github-token']()}\n")
    assert len(_questions(inst)) == 1


def test_a_path_the_owner_let_be_stays_quiet(inst):
    rel = "1_projects/access.md"
    rsf.put_text(inst.base / rel, f"{TOKENS['slack-token']()}\n")
    _close(inst)
    (item,) = _questions(inst)
    rsf.put_text(inst.queue, rsf.EMPTY_QUEUE)
    rsf.put_text(inst.archive, rsf.put_off("2099-01-01", item.subject).replace(rsf.QUESTION_TYPE, TYPE))
    _again(inst, rel, "one more line\n")
    assert _questions(inst) == []
    assert "one more line" in inst.delivered(rel)


# --- what is no credential ----------------------------------------------------------------------


def _fernet() -> str:
    return base64.urlsafe_b64encode(b"\x80" + bytes(8) + os.urandom(16 + 32 + 32)).decode("ascii")


def test_prose_about_keys_and_the_encrypted_store_raise_nothing(inst):
    rsf.put_text(inst.base / "1_projects/prose.md", "Keys begin with `sk-`, tokens with `ghp_` and `xoxb-`.\n")
    rsf.put_text(inst.base / "_system/state/secrets.enc.json", json.dumps({"BOARD_TOKEN": _fernet()}) + "\n")
    _close(inst)
    assert _questions(inst) == []
    assert "sk-" in inst.delivered("1_projects/prose.md")
    assert inst.delivered("_system/state/secrets.enc.json")


def test_a_plain_value_in_the_encrypted_store_is_reported(inst):
    value = _rand(30)
    rsf.put_text(inst.base / "_system/state/secrets.enc.json", json.dumps({"BOARD_TOKEN": value}) + "\n")
    res = _close(inst)
    (item,) = _questions(inst)
    assert item.subject.endswith("secrets.enc.json")
    _hidden(value, said(res), _whole_queue(inst), inst.delivered_message())


# --- when a part of the machinery is missing --------------------------------------------------------


def _without_yaml(tmp_path: Path) -> dict:
    """The Python of a scheduler's sandbox: PyYAML was never installed."""
    rsf.put_text(tmp_path / "bare/yaml.py", "raise ImportError('No module named yaml')\n")
    return {"PYTHONPATH": str(tmp_path / "bare")}


def test_without_yaml_the_same_words_go_under_the_failures(inst, tmp_path):
    value = TOKENS["anthropic-key"]()
    rel = "1_projects/access.md"
    rsf.put_text(inst.base / rel, f"{value}\n")
    res = _close(inst, env=_without_yaml(tmp_path))
    queue = inst.delivered("_system/state/CLARIFICATIONS.md")
    lines = [ln for ln in queue.partition("### Scheduler failures")[2].splitlines() if rel in ln]
    assert len(lines) == 1, "not a word about the credential"
    assert "anthropic-key" in lines[0] and "revoke" in lines[0].lower()
    _hidden(value, said(res), queue, inst.delivered_message())
    assert value in inst.delivered(rel)


def _no_scanner(inst, scanner: str | None = None) -> None:
    program = inst.root / "scripts/lib/secret_rules.py"
    assert program.is_file(), "missing feature: scripts/lib/secret_rules.py"
    program.unlink()
    if scanner:
        rsf.put_text(program, scanner)
    inst.git("add", "-A", "scripts")
    inst.git("commit", "-q", "-m", "a clone without the scanner [scheduled]")
    inst.git("push", "-q", "origin", "main")


@pytest.mark.parametrize("scanner", [None, "raise SystemExit('broken')\n"], ids=["missing", "broken"])
def test_a_scan_that_did_not_run_is_said_and_the_tick_delivers(inst, scanner):
    _no_scanner(inst, scanner)
    rsf.put_text(inst.base / "1_projects/plain.md", "nothing secret\n")
    res = _close(inst)
    assert "credential scan did not run" in said(res)
    assert "credential scan did not run" in inst.delivered_message().partition("\n\n")[2]
    # The trailers are read from the last paragraph, so the sentence stands before them.
    last = inst.delivered_message().strip().split("\n\n")[-1]
    assert "Minder-Tick-Run:" in last and "credential" not in last
    assert inst.delivered("1_projects/plain.md") == "nothing secret\n"


@pytest.mark.parametrize("scans", [False, True])
def test_a_squashed_delivery_says_that_the_scan_did_not_run(inst, tmp_path, scans):
    """In the cloud the message on `main` is written anew from what the squash is handed."""
    if not scans:
        _no_scanner(inst)
    _, env = tsf._install_fake_gh(tmp_path, inst.origin)
    rsf.put_text(inst.root / ".scheduler-state/start-branch", "claude/sandbox-1\n")
    rsf.put_text(inst.base / "1_projects/plain.md", "nothing secret\n")
    res = _close(inst, env=env)
    assert res.returncode == 0 and "squash-merged" in said(res), said(res)
    body = (tmp_path / "fake-gh-state/merge-body").read_text(encoding="utf-8")
    assert ("credential scan did not run" in body) is not scans, body
    assert "Minder-Tick-Run:" in body.strip().split("\n\n")[-1], body


@pytest.mark.parametrize("scans", [False, True])
def test_the_body_the_connector_is_given_says_it_too(inst, scans):
    """Step 5b of the prompts asks for it when `gh` cannot reach the repository."""
    if not scans:
        _no_scanner(inst)
    rsf.put_text(inst.base / "1_projects/plain.md", "nothing secret\n")
    assert _close(inst).returncode == 0
    res = inst.run(sys.executable, "scripts/lib/tick_identity.py", "squash-body")
    assert ("credential scan did not run" in res.stdout) is not scans, res.stdout
    assert "Minder-Tick-Run:" in res.stdout.strip().split("\n\n")[-1]


@pytest.mark.parametrize("earlier,scans", [(True, True), (False, True), (True, False)],
                         ids=["said before", "nothing to say", "said before and again"])
def test_a_failure_note_keeps_what_a_folded_commit_said_of_its_scan(inst, earlier, scans):
    """Its own scan reads the folded files again; the words stay, to the careful side."""
    words = "credential scan did not run (scripts/lib/secret_rules.py ended with 77)"
    if not scans:
        _no_scanner(inst)
    rel = f"{inst.base_name}/1_projects/earlier.md"
    rsf.put_text(inst.root / rel, "earlier\n")
    rsf.put_text(inst.root / ".scheduler-state/staged-paths", f"{rel}\n")
    inst.git("add", rel)
    said_then = ["-m", words] if earlier else []
    inst.git("commit", "-q", "-m", "scheduler/lint: x [scheduled]", *said_then, "-m", f"Minder-Tick-Base: {'a' * 40}")
    res = inst.run("bash", "scripts/scheduler/ship-failure-note.sh", "finalize-tick failed", "lint-nightly")
    assert res.returncode == 0 and inst.delivered("1_projects/earlier.md") == "earlier\n", said(res)
    inst.git("fetch", "-q", "origin")
    message = inst.git("log", "-1", "--format=%B", "origin/main")
    assert message.count(words) == earlier, message
    assert message.count("credential scan did not run") == earlier + (not scans), message
    assert "Minder-Tick-Run:" in message.strip().split("\n\n")[-1], message


def test_no_other_words_of_the_commit_reach_the_squash(inst):
    inst.git("commit", "-q", "--allow-empty", "-m", "scheduler/lint: x [scheduled]", "-m", "Words of somebody else.")
    res = inst.run(sys.executable, "scripts/lib/tick_identity.py", "squash-body")
    assert "somebody else" not in res.stdout


def test_a_tick_whose_scan_ran_does_not_speak_of_it(inst):
    rsf.put_text(inst.base / "1_projects/plain.md", "nothing secret\n")
    res = _close(inst)
    assert "credential scan" not in said(res) + inst.delivered_message()


# --- the scanner by itself -------------------------------------------------------------------------


def _scan(root: Path, *paths: str) -> subprocess.CompletedProcess:
    program = lf.REPO_ROOT / "scripts/lib/secret_rules.py"
    assert program.is_file(), "missing feature: scripts/lib/secret_rules.py"
    # `-S` leaves out every installed package: the rules need the standard library only.
    return subprocess.run([sys.executable, "-S", str(program), "scan", "--paths-from", "-"], cwd=root,
                          input="".join(f"{p}\n" for p in paths), capture_output=True, text=True, encoding="utf-8")


def test_the_scan_names_what_it_was_given_and_nothing_else(tmp_path):
    value = TOKENS["github-token"]()
    for name in ("asked.md", "not-asked.md"):
        rsf.put_text(tmp_path / name, f"{value}\n")
    rsf.put_text(tmp_path / "clean.md", "clean\n")
    res = _scan(tmp_path, "asked.md", "clean.md", "gone.md")
    assert "asked.md" in res.stdout and "github-token" in res.stdout, said(res)
    assert not [n for n in ("not-asked", "clean.md") if n in said(res)]
    _hidden(value, said(res))
    assert _scan(tmp_path, "clean.md").stdout.strip() == ""


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such names")
def test_a_control_character_in_a_name_is_not_printed(tmp_path):
    rsf.put_text(tmp_path / "red\x1b[31m.md", f"{TOKENS['github-token']()}\n")
    res = _scan(tmp_path, "red\x1b[31m.md")
    assert "github-token" in res.stdout and "\x1b" not in said(res)


def test_the_gate_and_the_scan_share_their_rules():
    """One list: a shape added to the gate is a shape the ticks report."""
    assert (lf.REPO_ROOT / "scripts/lib/secret_rules.py").is_file(), "missing feature: scripts/lib/secret_rules.py"
    done = subprocess.run([sys.executable, "-c", (
        "import sys; sys.path.insert(0, 'scripts')\n"
        "import check_secrets\n"
        "from lib import secret_rules\n"
        "assert check_secrets.CONTENT_PATTERNS is secret_rules.CONTENT_PATTERNS\n"
        "assert check_secrets.NAME_RULES is secret_rules.NAME_RULES\n")],
        cwd=lf.REPO_ROOT, capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr


# --- a role's own commit ------------------------------------------------------------------------------


def test_the_roles_tick_scans_a_roles_paths_before_it_commits_them():
    """A role's work is committed by the skill, past `stage.sh`."""
    text = lf.skill_text("minder-mem-roles")
    scanned = text.find("secret_rules.py scan --paths-from")
    assert scanned != -1, "a role's paths are committed without a look"
    assert "git commit" in text[scanned:], "the look comes after the commit"
