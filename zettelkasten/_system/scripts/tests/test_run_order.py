"""What a run does in which order around the lock.

The lock comes first and the ledger second; a role is looked at again just before it is
sent; and whoever moves the tree without a lock of its own asks a second time, directly
before the first change. Programs are run; of the skills, whose steps a model carries
out, only the order of the commands they give is read.
"""

from __future__ import annotations

import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _locks_fixture as lf  # noqa: E402
import _roles_fixture as rf  # noqa: E402
import run_steps_fixtures as rsf  # noqa: E402
from _locks_fixture import OTHER_SESSION, SESSION, said  # noqa: E402
from run_steps_fixtures import _no_outer_session, _trees, make_clone, make_instance  # noqa: E402,F401
from tests._install_fixture import write  # noqa: E402
from tests._landing_fixture import LandingCase  # noqa: E402

PIPELINES = ("process", "maintain", "lint", "agent-lens", "content", "roles")


# --- the ledger of a run --------------------------------------------------------------


@pytest.fixture
def inst(tmp_path, make_instance):  # noqa: F811
    return make_instance(tmp_path)


def test_a_run_opens_its_ledger_under_its_own_lock_after_a_crash(inst):
    """The unfinished ledger is a dead run's; the lock is this one's, by its token."""
    inst.begin(session=OTHER_SESSION)
    dead = inst.ledger()["run_id"]
    token = lf.acquire(inst, "lint")
    res = inst.steps("begin", "lint", "--token", token)
    assert res.returncode == 0, said(res)
    assert inst.ledger()["run_id"] != dead


@pytest.mark.parametrize("extra", [(), ("--token", "tok-somebody-elses")], ids=["no token", "a wrong token"])
@pytest.mark.parametrize("holder", ["lint", "process"])
def test_no_ledger_is_opened_while_another_run_holds_the_base(inst, holder, extra):
    lf.put_lock(inst, holder)
    res = inst.steps("begin", "lint", *extra)
    assert res.returncode not in (0, 2), said(res)
    assert holder in said(res)
    assert not inst.ledger_path().exists()


def test_the_ledger_of_a_rival_is_left_alone(inst):
    lf.put_lock(inst, "process")
    inst.put_ledger({"A.1": "done"}, session=OTHER_SESSION)
    before = inst.ledger_path().read_bytes()
    assert inst.steps("begin", "lint", "--token", "tok-mine").returncode not in (0, 2)
    assert inst.ledger_path().read_bytes() == before


def test_a_rerun_in_the_same_tick_keeps_its_ledger(inst):
    inst.open_tick()
    token = lf.acquire(inst, "lint")
    assert inst.steps("begin", "lint", "--token", token).returncode == 0
    assert inst.steps("owe", "lint", "scans").returncode == 0
    inst.set_results(A_1="done")
    first = inst.ledger()
    assert inst.steps("begin", "lint", "--token", token).returncode == 0
    assert inst.ledger() == first


@pytest.mark.parametrize("held", [None, "maintain"])
def test_a_token_whose_lock_is_gone_opens_no_ledger(inst, held):
    """Cleared before the ledger was opened, or the token of another routine's lock."""
    if held:
        lf.put_lock(inst, held, token="tok-mine", session=SESSION)
    res = inst.steps("begin", "lint", "--token", "tok-mine")
    assert res.returncode not in (0, 2), said(res)
    assert not inst.ledger_path().exists()


@pytest.mark.parametrize("token,opens", [((), True), (("--token", "tok-lost"), False)], ids=["no token", "a lost token"])
def test_an_unfinished_ledger_excuses_only_a_call_without_a_token(inst, token, opens):
    """An older skill opens its ledger first, takes a lock without a session after it, and
    knows no token."""
    inst.begin()
    lf.put_lock(inst, "lint", age=0, token="tok-held", session=None)
    before = inst.ledger_path().read_bytes()
    res = inst.steps("begin", "lint", *token)
    assert (res.returncode == 0) is opens, said(res)
    assert opens or inst.ledger_path().read_bytes() == before


def test_a_skill_of_an_older_release_still_opens_its_ledger_before_its_lock(inst):
    assert inst.steps("begin", "lint").returncode == 0


@pytest.mark.parametrize("unfinished", [False, True])
@pytest.mark.parametrize("held", [False, True])
@pytest.mark.parametrize("given", [("--token", ""), ("--token=",)], ids=["two words", "one word"])
def test_an_empty_token_is_a_wrong_token(inst, given, held, unfinished):
    """`--token "$TOKEN"` of a shell that lost the variable."""
    if unfinished:
        inst.begin()
    if held:
        lf.put_lock(inst, "lint", age=0, session=SESSION)
    path = inst.ledger_path()
    before = path.read_bytes() if unfinished else None
    res = inst.steps("begin", "lint", *given)
    assert res.returncode not in (0, 2), said(res)
    assert (path.read_bytes() if path.exists() else None) == before


# --- one base ------------------------------------------------------------------------------------


@pytest.fixture(params=[("zettelkasten", ".shadow"), ("mybase", ".shadow"), ("zettelkasten", "archive")],
                ids=["a hidden one", "a hidden one beside a renamed base", "a second one"])
def two_bases(request, make_clone, tmp_path):
    """The clone, and a folder beside its base that looks like one."""
    name, other = request.param
    clone = lf.make_dead_quiet(make_clone(tmp_path, base_name=name))
    rsf.put_text(clone.root / other / "_system/scripts/roles_run.py", "")
    rsf.put_text(clone.root / other / "_sources/README.md", "")
    return clone, clone.root / other


def test_the_ledger_is_opened_under_the_lock_where_it_was_taken(two_bases):
    inst, _ = two_bases
    token = lf.acquire(inst, "lint")
    assert lf.lock_path(inst, "lint").is_file()
    res = inst.steps("begin", "lint", "--token", token)
    assert res.returncode == 0, said(res)
    assert inst.ledger_path().exists()


def test_a_lock_in_the_other_folder_proves_nothing(two_bases):
    inst, other = two_bases
    rsf.put_text(other / "_sources" / lf.lock_path(inst, "lint").name,
                 f"{lf.iso(time.time())} — /minder:mem:lint\ntoken: tok-mine\nsession: {SESSION}\n")
    res = inst.steps("begin", "lint", "--token", "tok-mine")
    assert res.returncode not in (0, 2), said(res)
    assert not inst.ledger_path().exists()


def test_a_wrong_token_is_refused_beside_another_folder_too(two_bases):
    inst, _ = two_bases
    lf.acquire(inst, "lint")
    assert inst.steps("begin", "lint", "--token", "tok-wrong").returncode not in (0, 2)
    assert not inst.ledger_path().exists()


# --- the commands a skill text prints ------------------------------------------------------------


TEXTS = sorted(path for folder in ("skills", "scheduler", "claude-code/rules")
               for path in (lf.REPO_ROOT / "integrations" / folder).rglob("*.md"))


def _lock_commands(text: str) -> list:
    """What a reader would run: the lines of the blocks and the inline code, a wrapped one
    too. An option the prose adds to a command stands alone in inline code after it."""
    found = []
    for n, part in enumerate(re.split(r"(?m)^[ \t]*```.*$", text)):
        pieces = part.splitlines() if n % 2 else re.findall(r"`([^`]+)`|(?m:^)(#+ )", part)
        for piece in pieces:
            words = piece if isinstance(piece, str) else piece[0]
            if not words:
                found.append(None)              # a heading: what follows adds to nothing above it
                continue
            words = re.sub(r"\{[^}]*\}", "x", " ".join(words.split())).replace("<skill>", "lint")
            command = re.search(r"locks\.py\"? ([a-z].*)", words)
            if command:
                found.append(shlex.split(command.group(1)))
            elif re.match(r"--(token|under|for) \S", words) and found and found[-1]:
                found.append(found[-1] + shlex.split(words))
    return [args for args in found if args]


def _accepted(inst, args: list) -> bool:
    res = lf.locks(inst, *args)
    return "usage:" not in res.stderr


def test_the_program_accepts_every_command_the_skills_print(inst):
    printed = {tuple(args): path for path in TEXTS for args in _lock_commands(path.read_text(encoding="utf-8"))}
    assert {"acquire", "release", "check", "clear"} <= {args[0] for args in printed}, "the reader finds nothing"
    refused = [f"{path.parent.name}: {' '.join(args)}" for args, path in printed.items() if not _accepted(inst, list(args))]
    assert not refused, refused


@pytest.mark.parametrize("text,accepted", [
    ("Run `locks.py check\n   --for save`.", [True]),
    ("```bash\npython3 \"$X\"/scripts/lib/locks.py check --for save\n```\n\nInside, add `--token {token of\nit}`.",
     [True, False]),
    ("```bash\npython3 locks.py acquire resolve\n```\n\nInside, add `--under {token}`.", [True, True]),
    ("`locks.py free lint`", [False]),
])
def test_the_reader_of_the_commands_sees_what_a_person_would(inst, text, accepted):
    assert [_accepted(inst, args) for args in _lock_commands(text)] == accepted


def test_inside_resolve_a_person_is_added_under_its_lock_without_a_check_of_its_own(inst):
    token = lf.acquire(inst, "resolve")
    assert lf.locks(inst, "check", "--for", "person-add").returncode == 1
    assert lf.locks(inst, "acquire", "person-add", "--under", token).returncode == 0
    text = lf.skill_text("minder-mem-person-add")
    first = text[_first(text, r"### Step 1\b"):_first(text, r"### Step 2\b")]
    assert "--token" not in first, "the check knows no token"
    assert re.search(r"(?i)resolve", first), "it does not say what a resolve session does instead"
    assert "--under" in text


# --- the order a skill gives ---------------------------------------------------------------


def _first(text: str, pattern: str, start: int = 0) -> int:
    found = re.search(pattern, text[start:])
    assert found, f"the skill gives no command {pattern!r}"
    return start + found.start()


@pytest.mark.parametrize("skill", PIPELINES)
def test_a_pipeline_takes_the_lock_before_it_opens_its_ledger(skill):
    text = lf.skill_text(f"minder-mem-{skill}")
    taken = _first(text, rf"locks\.py acquire {skill}\b")
    opened = _first(text, rf"run_steps\.py begin {skill}\b[^\n]*--token\b")
    assert taken < opened
    assert _first(text, rf"locks\.py release {skill}\b[^\n]*--token\b") > taken


ASKS_ABOUT_FRESHNESS = ("process", "lint", "maintain", "agent-lens")


@pytest.mark.parametrize("skill", ASKS_ABOUT_FRESHNESS)
def test_the_owner_is_asked_before_the_lock_is_taken(skill):
    """An answer may take a day, and the base would be held for as long."""
    text = lf.skill_text(f"minder-mem-{skill}")
    asked = _first(text, r"remote_ahead > 0")
    assert asked < _first(text, rf"locks\.py acquire {skill}\b"), "the lock is taken first"
    assert not re.search(r"before\s+the\s+freshness\s+check", text), "it still orders the lock before the question"


@pytest.mark.parametrize("skill", ASKS_ABOUT_FRESHNESS)
def test_a_run_nobody_watches_is_told_to_skip_the_question(skill):
    """There the lock stays the first act."""
    text = lf.skill_text(f"minder-mem-{skill}")
    section = text[_first(text, r"## Pre-flight: data freshness"):].partition("\n---")[0]
    assert "--no-sync-check" in section
    assert re.search(r"(?i)unattended|autonomous|\bschedule[rd]?\b|\btick\b", section), "a tick would wait for an answer"


def test_lint_takes_the_lock_before_the_views_and_frees_it_when_they_fail():
    text = lf.skill_text("minder-mem-lint")
    taken = _first(text, r"locks\.py acquire lint\b")
    views = _first(text, r"regen_all\.py")
    assert taken < views
    section = text[views:_first(text, r"\n#{2,4} ", views)]
    assert "locks.py release lint" in section, "a failed regeneration leaves the lock behind"


@pytest.mark.parametrize("folder,change", [
    ("minder-mem-save", r"normalize_portable_name"),
    ("minder-mem-sync-data", r"git stash push"),
    ("minder-mem-sync-data", r"git pull --rebase"),
])
def test_who_moves_the_tree_asks_again_before_the_first_change(folder, change):
    text = lf.skill_text(folder)
    body = text.index("\n## Pipeline")
    changed = _first(text, change, body)
    asked = [m.start() for m in re.finditer(r"locks\.py check\b", text)]
    assert any(at < body for at in asked), "the check before anything else is gone"
    assert any(body < at < changed for at in asked), f"no second look before `{change}`"


def test_a_sync_inside_a_tick_sees_its_own_record(inst):
    inst.open_tick("scheduler/lint", SESSION)
    res = lf.locks(inst, "check", "--for", "sync-data")
    assert res.returncode == 0, said(res)
    inst.open_tick("scheduler/lint", OTHER_SESSION)
    assert lf.locks(inst, "check", "--for", "sync-data").returncode == 1


# --- a role that was paused in between --------------------------------------------------------


RUNNER = lf.REPO_ROOT / "zettelkasten/_system/scripts/roles_run.py"


def _roles(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(RUNNER), *args, "--base", str(rf.repo_base(repo)),
                           "--repo", str(repo)], capture_output=True, text=True, encoding="utf-8")


@pytest.fixture
def roles_repo(tmp_path):
    repo = rf.init_repo(tmp_path)
    rf.write_role(rf.repo_base(repo), "watcher", role_id="watcher", status="active")
    rsf.put_json(repo / ".scheduler-state/steps/roles.json", {"run_id": "roles-20261201T000000Z-aaaa"})
    assert _roles(repo, "tick-begin").returncode == 0
    return repo


def test_a_role_that_is_no_longer_active_is_not_sent(roles_repo):
    status = "paused"
    listed = _roles(roles_repo, "due", "--now", "2026-12-01T12:00:00+00:00")
    assert "watcher" in listed.stdout, said(listed)
    rf.write_role(rf.repo_base(roles_repo), "watcher", role_id="watcher", status=status)
    res = _roles(roles_repo, "role-begin", "--role", "watcher")
    assert res.returncode != 0 and res.stdout.strip() == "", "a snapshot was taken for the dispatch"
    assert status in res.stderr
    kept = roles_repo / ".scheduler-state/steps/roles/roles-20261201T000000Z-aaaa/watcher.json"
    assert status in kept.read_text(encoding="utf-8"), "the tick cannot say why it was not sent"


def test_an_active_role_is_sent_on_a_day_it_is_not_due(roles_repo):
    rf.write_role(rf.repo_base(roles_repo), "watcher", role_id="watcher", status="active",
                  cadence="weekly mon 07:00")
    not_due = _roles(roles_repo, "due", "--now", "2026-12-01T12:00:00+00:00")
    assert "watcher" not in not_due.stdout or '"due": false' in not_due.stdout, said(not_due)
    res = _roles(roles_repo, "role-begin", "--role", "watcher")
    assert res.returncode == 0 and Path(res.stdout.strip()).is_file(), said(res)


# --- an update --------------------------------------------------------------------------------

# Takes the base the moment a file with this ending is written by the update itself, the
# way a scheduled run starts beside it. It sees the process from inside, so nothing here
# depends on how fast the update is.
_TAKES = '''
import os, sys, time
def _look(event, args):
    if event not in ("open", "os.rename", "os.replace", "subprocess.Popen"):
        return
    lock, landed = os.environ["TAKES_LOCK"], os.environ["TAKES_WHEN"]
    try:
        now = open(landed, encoding="utf-8").read() if event != "open" else ""
    except OSError:
        now = ""
    if "1.9.0" in now and not os.path.exists(lock):
        with open(lock, "w", encoding="utf-8") as handle:
            handle.write(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()) + " \\u2014 /minder:mem:process\\n"
                         "token: tok-held\\nsession: sess-tick-0\\nhost: test-host\\n")
sys.addaudithook(_look)
'''


class UpdateTests(LandingCase):

    def setUp(self):
        super().setUp()
        # What tells the programs which folder is the base.
        write(self.clone, "zettelkasten/_system/scripts/roles_run.py", "# marker\n")
        write(self.clone, "zettelkasten/_sources/.gitkeep", "")
        write(self.clone, ".gitignore", "*/_sources/.*.lock\n")
        self.commit("a base")
        self.lock = self.clone / "zettelkasten/_sources/.processing.lock"

    def _take(self) -> None:
        write(self.clone, "zettelkasten/_sources/.processing.lock",
              f"{lf.iso(time.time())} — /minder:mem:process\ntoken: tok-held\nsession: sess-tick-0\nhost: h\n")

    def test_an_update_does_not_start_in_a_taken_base(self):
        self._take()
        before = self.state()
        res = self.sync()
        self.assertNotEqual(res.returncode, 0, said(res)[-1500:])
        self.assertIn("process", said(res))
        self.assertEqual(self.state()["files"], before["files"])

    def test_an_update_stops_when_the_base_is_taken_after_the_scripts_landed(self):
        write(self.tmp, "hook/sitecustomize.py", _TAKES)
        res = self.sync(env={"PYTHONPATH": str(self.tmp / "hook"), "TAKES_LOCK": str(self.lock),
                             "TAKES_WHEN": str(self.clone / "scripts/helper.sh")})
        self.assertTrue(self.lock.exists(), "the test did not take the base")
        self.assertNotEqual(res.returncode, 0, said(res)[-1500:])
        self.assertIn("process", said(res))
        self.assertEqual(self.read("docs/a.md"), "a, 1.8.0\n")
        self.assertEqual(self.read("integrations/VERSION"), "1.8.0\n")
        self.lock.unlink()
        self.synced()
        self.assertEqual(self.read("docs/a.md"), "a, 1.9.0\n", "the next run did not finish it")

    def test_an_update_of_a_free_base_lands(self):
        self.synced()
        self.assertEqual(self.read("docs/a.md"), "a, 1.9.0\n")
