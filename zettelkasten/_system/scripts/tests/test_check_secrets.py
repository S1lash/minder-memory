"""Tests for scripts/check_secrets.py — the tracked-secrets invariant.

The invariant (SDD §5.9 "Secret-bearing"; PRE-FLIGHT PR1-D12): no file in git's
index carries a plaintext credential — by name, by content, or by being the
decrypted file the roles runner writes — and the one tracked credential store,
`zettelkasten/_system/state/secrets.enc.json`, holds only Fernet ciphertext.

Coverage:
- every name pattern of PR1-D12 is red, case-insensitively; an ordinary
  sibling name is green
- a binary file (NUL in the first 8 KiB) gets the name scan only
- the index decides, not the disk: staged-but-uncommitted is red, untracked green
- every content pattern of PR1-D12 is red, reported as `path:line pattern-name`
  with the value never echoed; the bare prefixes as the plan itself writes
  them, public-key armour and a token assembled at run time are green
- `roles_config.secrets_file(base)` resolving inside the work tree is red
- the credential store: valid ciphertext green, plaintext / too short /
  non-base64url / invalid JSON red with the value never echoed, absent green
  with `no store`
- a Cyrillic path (which git quotes without `-z`) is reported verbatim
- a git-less root (release's assembled skeleton) is checked over every file
  under it, `.git/` excluded
- exit codes per the PR1-D1 result protocol: 0 green, 1 red, 2 could not run
  (a missing or unreadable root)
- the real tree is green (AC10), and the invariant runs under `verify --fast` (A5)

Every fixture is a temp git repo built in the test. Every synthetic token is
assembled at run time from fragments, so this file itself carries no literal
that a content pattern matches — the same rule the check's red message teaches.

Interface (PR1-D12 resolutions): `--root PATH` names the repository to check;
the check imports the engine's own `roles_config` from
`zettelkasten/_system/scripts`, not the checked tree's.
"""

from __future__ import annotations

import base64
import json
import os
import random
import re
import string
import subprocess
import sys
import time
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(_REPO / "scripts"))

import check_secrets  # type: ignore  # noqa: E402

SCRIPT = Path(check_secrets.__file__).resolve()
STORE_REL = "zettelkasten/_system/state/secrets.enc.json"

_RNG = random.SystemRandom()
_ALNUM = string.ascii_letters + string.digits
_URLSAFE = _ALNUM + "_-"


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True, text=True, check=True,
    ).stdout


def _rand(n: int, alphabet: str = _ALNUM) -> str:
    return "".join(_RNG.choice(alphabet) for _ in range(n))


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_bytes(data.encode("utf-8"))


def _repo(tmp_path: Path, files: dict, *, commit: bool = True) -> Path:
    """A git repo holding `files` ({relpath: text|bytes}), added and committed."""
    root = (tmp_path / "repo").resolve()
    root.mkdir()
    _git(root.parent, "init", "--quiet", str(root))
    _git(root, "config", "user.email", "secrets@test")
    _git(root, "config", "user.name", "secrets")
    _write(root / "README.md", "fixture\n")
    for rel, data in files.items():
        _write(root / rel, data)
    _git(root, "add", "-A")
    if commit:
        _git(root, "commit", "--quiet", "-m", "seed")
    return root


def _run(root: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root), *args],
        capture_output=True, encoding="utf-8", errors="replace", env=full_env,
        timeout=120,
    )


def _out(proc: subprocess.CompletedProcess) -> str:
    return (proc.stdout or "") + (proc.stderr or "")


def _assert_not_echoed(proc: subprocess.CompletedProcess, value: str) -> None:
    out = _out(proc)
    assert value not in out, "the secret value was echoed"
    # A truncated echo is still an echo: no 12-character slice of the value's
    # random tail may appear either.
    tail = value[-24:]
    for i in range(0, len(tail) - 11):
        assert tail[i:i + 12] not in out, "part of the secret value was echoed"


# --------------------------------------------------------------------------
# synthetic tokens — assembled at run time, one per content pattern of PR1-D12
# --------------------------------------------------------------------------

def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _jwt() -> str:
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64url(json.dumps({"sub": _rand(10), "iat": 1700000000}).encode())
    return header + "." + payload + "." + _rand(43, _URLSAFE)


def _armour(kind: str) -> str:
    dashes = "-" * 5
    label = kind + "PRIVATE" + " KEY"
    body = "\n".join(_rand(64, _ALNUM + "+/") for _ in range(4))
    return (dashes + "BEGIN " + label + dashes + "\n" + body + "\n"
            + dashes + "END " + label + dashes + "\n")


TOKENS = {
    # each value: a builder returning one realistic synthetic credential
    "anthropic": lambda: "sk-" + "ant-" + "api03-" + _rand(93, _URLSAFE) + "AA",
    "openai": lambda: "sk-" + _rand(48),
    "github-classic": lambda: "ghp" + "_" + _rand(36),
    "github-fine-grained": lambda: "github" + "_pat_" + _rand(22) + "_" + _rand(59),
    "github-oauth": lambda: "gho" + "_" + _rand(36),
    "slack": lambda: "xox" + "b-" + _rand(12, string.digits) + "-"
    + _rand(13, string.digits) + "-" + _rand(24),
    "aws-access-key": lambda: "AK" + "IA" + _rand(16, string.ascii_uppercase + string.digits),
    "google-api-key": lambda: "AI" + "za" + _rand(35, _URLSAFE),
    "gitlab": lambda: "gl" + "pat-" + _rand(20),
    "google-oauth": lambda: "ya" + "29." + _rand(120, _URLSAFE),
    "huggingface": lambda: "h" + "f_" + _rand(34, string.ascii_letters),
    "stripe-live": lambda: "sk" + "_live_" + _rand(24),
    "jwt": _jwt,
    "telegram-bot": lambda: _rand(10, string.digits) + ":" + "AA" + _rand(33, _URLSAFE),
}

ARMOUR_KINDS = ["", "RSA ", "OPENSSH ", "EC ", "DSA "]


# --------------------------------------------------------------------------
# by name — over the index
# --------------------------------------------------------------------------

RED_NAMES = [
    ".env",
    "config/.env.local",
    ".env.production",
    # `.env*` per PR1-D12 / SDD §5.9 carries no carve-out, so the common
    # `.env.example` is red by the plan's letter (reported as a finding).
    ".env.example",
    "certs/server.pem",
    "keys/service.key",
    "keys/bundle.p12",
    "home/.ssh/id_rsa",
    "id_dsa",
    "deploy/id_ecdsa",
    "deploy/id_ed25519",
    "credentials",
    "aws/credentials.json",
    "zettelkasten/_system/state/secrets.env",
    "anywhere/deep/secrets.env",
]

GREEN_NAMES = [
    "docs/env.md",
    "notes/environment-setup.md",
    "keys.md",
    "scripts/monkey.py",
    "notes/pemmican.md",
    "notes/p12-notes.md",
    # PR1-D12 names the PRIVATE part of an ssh key pair only.
    "home/.ssh/id_rsa.pub",
    "deploy/id_ed25519.pub",
    "scripts/id_mapping.py",
    "docs/credential-store.md",
    # benign "secrets" names that exist in the real tree today (probe B §5)
    "zettelkasten/_system/scripts/roles_secrets.py",
    "notes/secrets-of-delegation.md",
]


@pytest.mark.parametrize("rel", RED_NAMES)
def test_secret_bearing_name_is_red(tmp_path: Path, rel: str) -> None:
    root = _repo(tmp_path, {rel: "placeholder\n"})
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    assert rel in _out(proc)


@pytest.mark.parametrize("rel", GREEN_NAMES)
def test_ordinary_name_is_green(tmp_path: Path, rel: str) -> None:
    root = _repo(tmp_path, {rel: "placeholder\n"})
    proc = _run(root)
    assert proc.returncode == 0, _out(proc)


@pytest.mark.parametrize("rel", [".ENV", "config/.Env.Local", "certs/server.PEM",
                                 "keys/Service.Key", "keys/bundle.P12", "home/.ssh/ID_RSA",
                                 "aws/Credentials.json", "deploy/SECRETS.ENV"])
def test_secret_bearing_name_matches_case_insensitively(tmp_path: Path, rel: str) -> None:
    # macOS and Windows filesystems are case-insensitive: `.ENV` is `.env` there.
    root = _repo(tmp_path, {rel: "placeholder\n"})
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    assert rel in _out(proc)


def test_staged_but_uncommitted_secret_name_is_red(tmp_path: Path) -> None:
    # The index is the subject (`git ls-files`), not HEAD.
    root = _repo(tmp_path, {".env": "placeholder\n"}, commit=False)
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    assert ".env" in _out(proc)


def test_untracked_secret_name_is_green(tmp_path: Path) -> None:
    # On disk but not in the index: not what reaches `origin`, not this check's subject.
    root = _repo(tmp_path, {})
    _write(root / ".env", "placeholder\n")
    proc = _run(root)
    assert proc.returncode == 0, _out(proc)


# --------------------------------------------------------------------------
# by content — over every tracked text file, value never echoed
# --------------------------------------------------------------------------

@pytest.mark.parametrize("kind", sorted(TOKENS))
def test_provider_token_is_red_and_never_echoed(tmp_path: Path, kind: str) -> None:
    token = TOKENS[kind]()
    root = _repo(tmp_path, {"notes/leak.md": f"line one\nline two\nvalue: {token}\n"})
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    # `path:line pattern-name` — the path, the line, then a name.
    assert re.search(r"(?m)^notes/leak\.md:3 \S", _out(proc)), _out(proc)
    _assert_not_echoed(proc, token)


@pytest.mark.parametrize("kind", ARMOUR_KINDS)
def test_private_key_armour_is_red_and_never_echoed(tmp_path: Path, kind: str) -> None:
    block = _armour(kind)
    root = _repo(tmp_path, {"notes/key.txt": "intro\n" + block})
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    assert re.search(r"(?m)^notes/key\.txt:2 \S", _out(proc)), _out(proc)
    body_line = block.splitlines()[1]
    _assert_not_echoed(proc, body_line)


def test_owner_data_is_scanned_too(tmp_path: Path) -> None:
    # A secret pasted into a note is exactly what reaches `origin`.
    token = TOKENS["github-classic"]()
    rel = "zettelkasten/_records/observations/20261012-note.md"
    root = _repo(tmp_path, {rel: f"---\nid: x\n---\n{token}\n"})
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    assert f"{rel}:4" in _out(proc)
    _assert_not_echoed(proc, token)


def test_content_red_message_says_how_to_write_a_synthetic_token(tmp_path: Path) -> None:
    # PR1-D12: "the check's red message says how to write a synthetic token".
    root = _repo(tmp_path, {"tests/test_x.py": f'T = "{TOKENS["slack"]()}"\n'})
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    assert "synthetic" in _out(proc).lower()


def test_bare_prefixes_as_the_plan_writes_them_are_green(tmp_path: Path) -> None:
    # The check's own source, the plan and probe docs name every prefix in
    # prose; a name is not a credential (AC10 needs the real tree green).
    doc = (
        "By content: private-key armour, `sk-ant-`, `sk-`, `ghp_`, `github_pat_`, "
        "`gho_`, `xox[baprs]-`, `AKIA…`, `AIza…`, `glpat-`, `ya29.`, `hf_`, "
        "`sk_live_`, JWT shape, Telegram bot-token shape.\n"
        "One provider-prefix literal, a synthetic `xox" + "b-` constant.\n"
        "Words that merely contain a prefix: task-runner, risk-free, desk-lamp.\n"
    )
    root = _repo(tmp_path, {"docs/patterns.md": doc})
    proc = _run(root)
    assert proc.returncode == 0, _out(proc)


def test_token_assembled_at_run_time_is_green(tmp_path: Path) -> None:
    # The remedy PR1-D12 prescribes for test fixtures must itself pass.
    src = 'UNDECLARED = "xox" + "b-" + "undeclared-token-098765"\n'
    root = _repo(tmp_path, {"tests/test_fixture.py": src})
    proc = _run(root)
    assert proc.returncode == 0, _out(proc)


def test_binary_file_gets_no_content_scan(tmp_path: Path) -> None:
    # A NUL byte in the first 8 KiB marks a file binary: name scan only.
    token = TOKENS["github-classic"]()
    blob = b"\x89PNG\r\n\x1a\n\x00\x00" + token.encode() + b"\n"
    root = _repo(tmp_path, {"assets/image.png": blob})
    proc = _run(root)
    assert proc.returncode == 0, _out(proc)


def test_binary_file_still_gets_the_name_scan(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"certs/bundle.p12": b"\x30\x82\x00\x00binary\x00"})
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    assert "certs/bundle.p12" in _out(proc)


def test_nul_after_the_first_8_kib_is_still_text(tmp_path: Path) -> None:
    token = TOKENS["github-classic"]()
    data = ("a" * 100 + "\n") * 90  # 9090 bytes of text first
    blob = data.encode() + token.encode() + b"\n" + b"\x00"
    root = _repo(tmp_path, {"notes/long.txt": blob})
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    assert "notes/long.txt:91" in _out(proc)
    _assert_not_echoed(proc, token)


@pytest.mark.parametrize("label", ["PUBLIC KEY", "CERTIFICATE"])
def test_public_armour_is_green(tmp_path: Path, label: str) -> None:
    dashes = "-" * 5
    block = (dashes + "BEGIN " + label + dashes + "\n" + _rand(64, _ALNUM + "+/")
             + "\n" + dashes + "END " + label + dashes + "\n")
    root = _repo(tmp_path, {"certs/ca.txt": block})
    proc = _run(root)
    assert proc.returncode == 0, _out(proc)


# --------------------------------------------------------------------------
# the decrypted file — roles_config.secrets_file(base) outside the work tree
# --------------------------------------------------------------------------

def test_decrypted_file_resolving_inside_the_tree_is_red(tmp_path: Path) -> None:
    # `secrets_file` derives from `tempfile.gettempdir()`, which honours
    # TMPDIR; pointing it inside the work tree breaks the contract.
    root = _repo(tmp_path, {})
    inside = root / "tmp-inside"
    inside.mkdir()
    proc = _run(root, env={"TMPDIR": str(inside), "TEMP": str(inside), "TMP": str(inside)})
    assert proc.returncode == 1, _out(proc)
    out = _out(proc)
    assert "secrets_file" in out or "secrets.env" in out, out


def test_decrypted_file_outside_the_tree_is_green(tmp_path: Path) -> None:
    root = _repo(tmp_path, {})
    outside = (tmp_path / "elsewhere").resolve()
    outside.mkdir()
    proc = _run(root, env={"TMPDIR": str(outside), "TEMP": str(outside), "TMP": str(outside)})
    assert proc.returncode == 0, _out(proc)


# --------------------------------------------------------------------------
# the tracked credential store
# --------------------------------------------------------------------------

def _fernet_shaped() -> str:
    """Version byte 0x80, 8-byte timestamp, 16-byte IV, ciphertext, 32-byte HMAC."""
    raw = (b"\x80" + int(time.time()).to_bytes(8, "big") + os.urandom(16)
           + os.urandom(32) + os.urandom(32))
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _store(values: dict) -> str:
    return json.dumps(values, indent=2, sort_keys=True) + "\n"


def test_store_with_ciphertext_values_is_green(tmp_path: Path) -> None:
    root = _repo(tmp_path, {STORE_REL: _store({"NOTION_TOKEN": _fernet_shaped(),
                                               "SLACK_TOKEN": _fernet_shaped()})})
    proc = _run(root)
    assert proc.returncode == 0, _out(proc)
    assert "no store" not in _out(proc)


def test_store_with_a_plaintext_value_is_red_and_never_echoed(tmp_path: Path) -> None:
    plaintext = "plain-" + _rand(30)
    root = _repo(tmp_path, {STORE_REL: _store({"NOTION_TOKEN": _fernet_shaped(),
                                               "SLACK_TOKEN": plaintext})})
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    assert STORE_REL in _out(proc)
    _assert_not_echoed(proc, plaintext)


def test_store_with_a_too_short_token_is_red(tmp_path: Path) -> None:
    # Matches `^gAAAAA…` but is shorter than any real Fernet token.
    short = "gAAAAA" + _rand(10, _URLSAFE)
    root = _repo(tmp_path, {STORE_REL: _store({"NOTION_TOKEN": short})})
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    _assert_not_echoed(proc, short)


def test_store_with_a_non_base64url_token_is_red(tmp_path: Path) -> None:
    bad = _fernet_shaped()[:-8] + "+/+/+/+/"
    root = _repo(tmp_path, {STORE_REL: _store({"NOTION_TOKEN": bad})})
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    _assert_not_echoed(proc, bad)


def test_store_that_is_not_valid_json_is_red(tmp_path: Path) -> None:
    # A tracked store that cannot be verified is not clean.
    plaintext = "plain-" + _rand(30)
    root = _repo(tmp_path, {STORE_REL: '{"NOTION_TOKEN": "' + plaintext + '",\n'})
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    assert STORE_REL in _out(proc)
    _assert_not_echoed(proc, plaintext)


def test_absent_store_is_green_and_says_so(tmp_path: Path) -> None:
    root = _repo(tmp_path, {})
    proc = _run(root)
    assert proc.returncode == 0, _out(proc)
    assert "no store" in _out(proc)


# --------------------------------------------------------------------------
# paths git would quote without -z
# --------------------------------------------------------------------------

def test_cyrillic_secret_name_is_reported_verbatim(tmp_path: Path) -> None:
    rel = "заметки/ключи/.env"
    root = _repo(tmp_path, {rel: "placeholder\n"})
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    assert rel in _out(proc)
    assert "\\320" not in _out(proc), "the path reached the output in git's quoted form"


def test_cyrillic_path_with_a_space_content_hit_is_reported_verbatim(tmp_path: Path) -> None:
    rel = "мои заметки/утечка ключа.md"
    token = TOKENS["stripe-live"]()
    root = _repo(tmp_path, {rel: f"первая строка\n{token}\n"})
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    assert f"{rel}:2" in _out(proc)
    _assert_not_echoed(proc, token)


def test_cyrillic_clean_tree_is_green(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"мои заметки/обычная заметка.md": "ничего секретного\n"})
    proc = _run(root)
    assert proc.returncode == 0, _out(proc)


# --------------------------------------------------------------------------
# exit codes — the PR1-D1 result protocol
# --------------------------------------------------------------------------

def test_clean_repo_exits_0(tmp_path: Path) -> None:
    root = _repo(tmp_path, {"notes/plain.md": "nothing here\n"})
    assert _run(root).returncode == 0


def _skeleton(tmp_path: Path, files: dict) -> Path:
    """A git-less assembled skeleton: every file under it is what ships."""
    root = (tmp_path / "skeleton").resolve()
    root.mkdir()
    _write(root / "README.md", "skeleton\n")
    for rel, data in files.items():
        _write(root / rel, data)
    return root


def test_gitless_skeleton_clean_is_green(tmp_path: Path) -> None:
    # Release's assembled phase runs the check over a tree with no `.git`.
    root = _skeleton(tmp_path, {"scripts/tool.py": "print('ok')\n",
                                "docs/env.md": "nothing secret\n"})
    proc = _run(root)
    assert proc.returncode == 0, _out(proc)


def test_gitless_skeleton_secret_name_is_red(tmp_path: Path) -> None:
    root = _skeleton(tmp_path, {"config/.env": "placeholder\n"})
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    assert "config/.env" in _out(proc)


def test_gitless_skeleton_secret_content_is_red_and_never_echoed(tmp_path: Path) -> None:
    token = TOKENS["huggingface"]()
    root = _skeleton(tmp_path, {"docs/guide.md": f"intro\n{token}\n"})
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    assert "docs/guide.md:2" in _out(proc)
    _assert_not_echoed(proc, token)


def test_unreadable_root_exits_2_with_a_reason(tmp_path: Path) -> None:
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root reads through permission bits")
    root = _skeleton(tmp_path, {"notes/a.md": "x\n"})
    root.chmod(0o000)
    try:
        if os.access(root, os.R_OK):
            pytest.skip("permission bits not enforced on this platform")
        proc = _run(root)
    finally:
        root.chmod(0o755)
    assert proc.returncode == 2, _out(proc)
    assert proc.stderr.strip(), "could-not-run carries its reason on stderr"


def test_missing_root_exits_2_with_a_reason(tmp_path: Path) -> None:
    proc = _run(tmp_path / "does-not-exist")
    assert proc.returncode == 2, _out(proc)
    assert proc.stderr.strip()


def test_name_and_content_hits_are_all_reported(tmp_path: Path) -> None:
    token = TOKENS["aws-access-key"]()
    root = _repo(tmp_path, {"certs/a.pem": "x\n", "notes/b.md": f"{token}\n"})
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    assert "certs/a.pem" in _out(proc)
    assert "notes/b.md:1" in _out(proc)
    _assert_not_echoed(proc, token)


def test_tracked_symlinks_do_not_stop_the_scan(tmp_path: Path) -> None:
    # The real tree tracks symlinks to directories (`.claude/skills/*`); the
    # scan must neither crash on them nor stop before the files after them.
    root = (tmp_path / "repo").resolve()
    root.mkdir()
    _git(root.parent, "init", "--quiet", str(root))
    _git(root, "config", "user.email", "secrets@test")
    _git(root, "config", "user.name", "secrets")
    _write(root / "skills-src" / "one" / "SKILL.md", "skill\n")
    try:
        (root / "a-link-dir").symlink_to("skills-src/one", target_is_directory=True)
        (root / "a-link-file").symlink_to("skills-src/one/SKILL.md")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable on this platform")
    token = TOKENS["gitlab"]()
    _write(root / "z-last.md", f"{token}\n")
    _git(root, "add", "-A")
    _git(root, "commit", "--quiet", "-m", "seed")
    proc = _run(root)
    assert proc.returncode == 1, _out(proc)
    assert "z-last.md:1" in _out(proc)
    _assert_not_echoed(proc, token)


# --------------------------------------------------------------------------
# the real tree (AC10)
# --------------------------------------------------------------------------

def test_real_tree_is_green() -> None:
    proc = _run(_REPO)
    assert proc.returncode == 0, _out(proc)


def test_invariant_runs_under_fast() -> None:
    # A5: the check finishes on the real tree well under 10 s (measured ~4.7 s),
    # so `verify --fast` keeps it.
    from lib.invariants import INVARIANTS  # type: ignore

    rows = [r for r in INVARIANTS if r.id == "tracked-secrets"]
    assert len(rows) == 1, "exactly one `tracked-secrets` row in the registry"
    assert rows[0].fast is True
