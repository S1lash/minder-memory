"""A lens the user made is the user's: saved by the ticks, kept out of a release, untouched by an update."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts"))

from lib import ownership  # noqa: E402

import run_steps_fixtures as rsf  # noqa: E402
from run_steps_fixtures import _no_outer_session, _trees, make_clone  # noqa: E402,F401
from tests._install_fixture import REPO, git, write  # noqa: E402
from tests._landing_fixture import LandingCase, manifest  # noqa: E402

LENSES = "zettelkasten/_system/registries/lenses"
MINE = f"{LENSES}/my-garden/prompt.md"
SHIPPED = f"{LENSES}/stalled-thread/prompt.md"
FRAME = f"{LENSES}/_frame.md"
PROMPT = "---\nid: my-garden\nname: Garden\ndescription: Looks at the beds\nstatus: active\ncadence: daily\n---\n"

DRAFTS = {"biometric-anomaly-narrator", "biometric-cross-domain", "biometric-life-synthesis", "time-allocation",
          "training-load-trend"}
ACTIVE = {"cognitive-model", "content-synthesis", "cross-domain-bridge", "decision-review", "energy-pattern",
          "global-navigator", "knowledge-emergence", "opportunity", "stalled-thread", "stated-vs-lived",
          "weekly-insights"}


# --- whose it is ------------------------------------------------------------------------------


def test_the_list_holds_every_lens_a_release_carried_with_its_status():
    assert hasattr(ownership, "SHIPPED_LENSES"), "missing feature: ownership.SHIPPED_LENSES"
    held = dict(ownership.SHIPPED_LENSES)
    # Only added to, so what a release once carried stays; a later lens may join.
    assert {k: held.get(k) for k in DRAFTS | ACTIVE} == {**dict.fromkeys(DRAFTS, "draft"),
                                                         **dict.fromkeys(ACTIVE, "active")}


@pytest.mark.parametrize("rel,owners", [
    (MINE, True), (f"{LENSES}/my-garden", True), (f"{LENSES}/stalled-thread-2/prompt.md", True),
    (SHIPPED, False), (f"{LENSES}/time-allocation/prompt.md", False), (FRAME, False),
    (f"{LENSES}/_shared/words.md", False), ("zettelkasten/_system/registries/AGENT_LENSES.md", False),
])
def test_a_lens_folder_the_engine_never_shipped_is_the_users(rel, owners):
    assert ownership.in_owner_space(rel, REPO) == owners
    assert ownership.is_engine_path(rel, REPO) != owners


# --- a tick --------------------------------------------------------------------------------------


@pytest.fixture
def inst(make_clone, tmp_path):
    clone = make_clone(tmp_path)
    clone.open_tick()
    return clone


def test_a_tick_delivers_the_users_lens_and_leaves_the_engines(inst):
    rsf.put_text(inst.root / MINE, PROMPT)
    rsf.put_text(inst.root / SHIPPED, "---\nid: stalled-thread\nstatus: active\n---\n\nmine now\n")
    res = inst.close()
    assert res.returncode == 0, res.stdout + res.stderr
    tracked = inst.git("ls-tree", "-r", "--name-only", "origin/main")
    tracked = getattr(tracked, "stdout", tracked)
    assert MINE in tracked, "the lens was left behind"
    assert SHIPPED not in tracked or "mine now" not in inst.delivered("_system/registries/lenses/stalled-thread/prompt.md")


# --- an update -------------------------------------------------------------------------------------


class UpdateTests(LandingCase):
    """The next release touches the lens folder; the user has a lens in it."""

    def setUp(self):
        super().setUp()
        write(self.up, ".engine-manifest.yml", manifest(f"{LENSES}/"))
        write(self.up, SHIPPED, "---\nid: stalled-thread\nstatus: active\n---\n")
        self.publish("a release with lenses")
        write(self.clone, MINE, PROMPT)

    def test_an_update_leaves_a_committed_lens_alone(self):
        self.commit("my lens")
        self.synced()
        self.assertEqual(self.read(MINE), PROMPT)
        self.assertIn("stalled-thread", self.read(SHIPPED))
        self.assertNotIn(MINE, git(self.clone, "status", "--porcelain").stdout)

    def test_an_update_leaves_an_unsaved_lens_alone(self):
        self.synced()
        self.assertEqual(self.read(MINE), PROMPT)


# --- a release ---------------------------------------------------------------------------------------


_MANIFEST = f"""version: 1
engine:
  - scripts/lib/
  - {LENSES}/
template: []
exclude: []
retired: []
"""


@pytest.fixture
def released(tmp_path):
    """A small authoring tree with one lens of the engine, its frame and one of the user's."""
    src, target = tmp_path / "src", tmp_path / "skeleton"
    (src / "scripts").mkdir(parents=True)
    for script in (REPO / "scripts").glob("*.py"):
        shutil.copy2(script, src / "scripts" / script.name)
    shutil.copytree(REPO / "scripts/lib", src / "scripts/lib", ignore=shutil.ignore_patterns("__pycache__"))
    write(src, ".engine-manifest.yml", _MANIFEST)
    write(src, MINE, PROMPT)
    write(src, SHIPPED, "---\nid: stalled-thread\nstatus: active\n---\n")
    write(src, f"{LENSES}/time-allocation/prompt.md", "---\nid: time-allocation\nstatus: active\n---\n")
    write(src, FRAME, "# Frame\n")
    res = subprocess.run([sys.executable, str(src / "scripts/release_engine.py"), "--target", str(target),
                          "--skip-gates"], capture_output=True, text=True, encoding="utf-8")
    assert res.returncode == 0, res.stdout + res.stderr
    return target, res.stdout + res.stderr


def test_a_release_leaves_the_users_lens_out_and_says_so(released):
    target, said = released
    assert not (target / MINE).parent.exists()
    assert "my-garden" in said


def test_a_release_carries_the_engines_lenses_as_they_ship(released):
    target, _ = released
    assert (target / FRAME).is_file()
    assert "status: active" in (target / SHIPPED).read_text(encoding="utf-8")
    assert "status: draft" in (target / LENSES / "time-allocation/prompt.md").read_text(encoding="utf-8")
