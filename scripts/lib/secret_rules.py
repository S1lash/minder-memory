#!/usr/bin/env python3
"""What a credential looks like: the one home of the shapes, by name and by content.

Two readers. `scripts/check_secrets.py` is the gate over a whole tree: red when
anything of these shapes is tracked. A scheduled run asks about the files it is
about to deliver, and there the answer holds nothing back: the notes are the
owner's and their repository is private, while a file kept behind may be a
recording nobody has twice. So a tick delivers and tells them
(`scripts/scheduler/report_credentials.py`).

    <paths, one per line> | python3 scripts/lib/secret_rules.py scan --paths-from -

One line per hit, `<rule>` TAB `<path>`, for files under the current directory.
Never the value: a path that holds one is shown with the rule's name in its
place, and control characters are escaped. A path that is gone is passed over,
and so is the content of a binary file and of a link.

Exit 0: the scan ran, whatever it found. Anything else: it did not, or not
over every file.

Standard library only: a scheduler's machine may have no package installed.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import re
import sys
from pathlib import Path

_SCRIPTS = str(Path(__file__).resolve().parents[1])
if _SCRIPTS not in sys.path:
    sys.path.append(_SCRIPTS)

from lib.portable import configure_std_streams, emit_lines  # noqa: E402

# The store of the roles' credentials, below the base: tracked on purpose, and
# every value in it is ciphertext.
STORE_REL_TO_BASE = "_system/state/secrets.enc.json"

BINARY_SNIFF_BYTES = 8192

# Fernet: version byte 0x80 | 8-byte timestamp | 16-byte IV | ciphertext in
# whole 16-byte AES blocks (at least one — PKCS7 always pads) | 32-byte HMAC.
FERNET_TOKEN_RE = re.compile(r"\AgAAAAA[A-Za-z0-9_-]+={0,2}\Z")
FERNET_VERSION = 0x80
FERNET_FIXED_BYTES = 1 + 8 + 16 + 32
FERNET_BLOCK = 16
FERNET_MIN_BYTES = FERNET_FIXED_BYTES + FERNET_BLOCK


# --------------------------------------------------------------------------
# the rules
# --------------------------------------------------------------------------

# By name — matched against the file's basename, case-insensitively.
NAME_RULES = (
    # environment files: `.env`, `.env.local`, `.env.production`, `.env.example`
    ("env-file", re.compile(r"\A\.env", re.IGNORECASE)),
    # PEM bundles: certificates with their private key, private keys
    ("pem-file", re.compile(r"\.pem\Z", re.IGNORECASE)),
    # raw private keys
    ("key-file", re.compile(r"\.key\Z", re.IGNORECASE)),
    # PKCS#12 keystores (certificate + private key)
    ("p12-file", re.compile(r"\.p12\Z", re.IGNORECASE)),
    # the private half of an ssh key pair; the `.pub` half is public by design
    ("ssh-private-key", re.compile(r"\Aid_(?:rsa|dsa|ecdsa|ed25519)(?!.*\.pub\Z)",
                                   re.IGNORECASE)),
    # cloud CLI credential files (`~/.aws/credentials`, `credentials.json`)
    ("credentials-file", re.compile(r"\Acredentials", re.IGNORECASE)),
    # the decrypted credential file the roles runner writes
    ("decrypted-secrets", re.compile(r"\Asecrets\.env\Z", re.IGNORECASE)),
)

# By content — one regex per credential shape, each needing a body long enough
# that the bare prefix written in prose (as this docstring and the plan write
# them) never matches. Columns: name, the literal anchors a match starts with,
# the full pattern, and whether the token is bounded — not glued to more token
# characters on either side, or `task-runner` would carry an OpenAI prefix and
# a base64 blob would yield a token from its middle.
#
# The anchors are what makes the scan fast: `bytes.find` on a literal runs in C
# over the whole file, and the full pattern is tried only where an anchor sits.
# One alternation regex with lookbehinds over every byte of the tree is ~40x
# slower, because a leading lookbehind defeats the regex engine's prefix skip.
CONTENT_PATTERNS = (
    # PEM private-key armour of any flavour: RSA, EC, DSA, OPENSSH, ENCRYPTED,
    # PKCS#8, PGP. Public keys and certificates are public and do not match.
    ("private-key-armour", (b"-" * 5 + b"BEGIN ",),
     rb"-{5}BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-{5}", False),
    # Anthropic API and admin keys
    ("anthropic-key", (b"sk-",), rb"sk-ant-[A-Za-z0-9_-]{32,}", True),
    # OpenAI keys: legacy `sk-` + 48 alphanumerics, and the project / service
    # account / admin forms with their own infix
    ("openai-key", (b"sk-",),
     rb"sk-(?:(?:proj|svcacct|admin)-[A-Za-z0-9_-]{20,}|[A-Za-z0-9]{32,})", True),
    # GitHub classic tokens: personal (ghp), OAuth (gho), user-to-server (ghu),
    # server-to-server (ghs), refresh (ghr)
    ("github-token", tuple(b"gh" + kind + b"_" for kind in (b"p", b"o", b"u", b"s", b"r")),
     rb"gh[pousr]_[A-Za-z0-9]{36}", True),
    # GitHub fine-grained personal access tokens
    ("github-fine-grained-token", (b"github_pat",), rb"github_pat_[A-Za-z0-9_]{60,}", True),
    # Slack bot / app / user / refresh / legacy tokens
    ("slack-token", (b"xox",), rb"xox[baprs]-[A-Za-z0-9-]{10,}", True),
    # AWS access key ids: long-term (AKIA) and temporary (ASIA)
    ("aws-access-key-id", (b"AKIA", b"ASIA"), rb"(?:AKIA|ASIA)[0-9A-Z]{16}", True),
    # Google API keys (Maps, Gemini, Firebase, ...)
    ("google-api-key", (b"AIza",), rb"AIza[0-9A-Za-z_-]{35}", True),
    # GitLab personal access tokens
    ("gitlab-token", (b"glpat",), rb"glpat-[0-9A-Za-z_-]{20,}", True),
    # Google OAuth 2.0 access tokens
    ("google-oauth-token", (b"ya29",), rb"ya29\.[0-9A-Za-z_-]{20,}", True),
    # Hugging Face user access tokens
    ("huggingface-token", (b"hf_",), rb"hf_[A-Za-z0-9]{30,}", True),
    # Stripe live secret and restricted keys
    ("stripe-live-key", (b"sk_live", b"rk_live"), rb"[sr]k_live_[0-9A-Za-z]{20,}", True),
    # JSON Web Tokens: three base64url segments, header and payload both JSON
    # objects (`{"` encodes to `eyJ`)
    ("jwt", (b"eyJ",),
     rb"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}", True),
    # Telegram bot tokens: numeric bot id, colon, 35-character secret. The
    # anchor sits after the id, so the match starts at the id's first digit.
    ("telegram-bot-token", (b":AA",), rb"[0-9]{8,10}:AA[0-9A-Za-z_-]{33}", True),
)

_NOT_AFTER_TOKEN = rb"(?<![A-Za-z0-9_-])"
_NOT_BEFORE_TOKEN = rb"(?![A-Za-z0-9_-])"
_TELEGRAM_ID_DIGITS = 10
_DIGITS = frozenset(b"0123456789")


def _compile(pattern: bytes, bounded: bool):
    return re.compile(_NOT_AFTER_TOKEN + pattern + _NOT_BEFORE_TOKEN if bounded else pattern)


_CONTENT_MATCHERS = tuple(
    (name, anchors, _compile(pattern, bounded))
    for name, anchors, pattern, bounded in CONTENT_PATTERNS)


def display(rel: str) -> str:
    """A listed path as printed: verbatim UTF-8, never git's quoted form."""
    return rel.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


def name_rule(rel: str) -> str | None:
    basename = display(rel).rsplit("/", 1)[-1]
    for rule_id, pattern in NAME_RULES:
        if pattern.search(basename):
            return rule_id
    return None


def is_binary(data: bytes) -> bool:
    return b"\0" in data[:BINARY_SNIFF_BYTES]


def _match_start(data: bytes, anchor_at: int, anchor: bytes) -> int:
    """Where a match anchored at `anchor_at` begins: the anchor itself, except
    for the Telegram shape, whose numeric id precedes its anchor."""
    if anchor != b":AA":
        return anchor_at
    start = anchor_at
    floor = max(0, anchor_at - _TELEGRAM_ID_DIGITS)
    while start > floor and data[start - 1] in _DIGITS:
        start -= 1
    return start


def _spans(data: bytes) -> list:
    """`(start, end, pattern-name)` of each credential-shaped span, in order."""
    found = {}
    for name, anchors, matcher in _CONTENT_MATCHERS:
        for anchor in anchors:
            at = data.find(anchor)
            while at != -1:
                start = _match_start(data, at, anchor)
                match = None if start in found else matcher.match(data, start)
                if match:
                    found[start] = (match.end(), name)
                at = data.find(anchor, at + 1)
    return [(start, *found[start]) for start in sorted(found)]


def content_hits(data: bytes) -> list:
    """`(line, pattern-name)` for each credential-shaped span; the span is not kept."""
    hits = []
    line = 1
    cursor = 0
    for start, _, name in _spans(data):
        line += data.count(b"\n", cursor, start)
        cursor = start
        hits.append((line, name))
    return hits


def store_problems(data: bytes) -> list:
    """Why the store is not all ciphertext — entry names only, never a value."""
    try:
        store = json.loads(data.decode("utf-8"))
    except UnicodeDecodeError:
        return ["not UTF-8 — it cannot be verified"]
    except json.JSONDecodeError as exc:
        return [f"not valid JSON (line {exc.lineno}, column {exc.colno}) — "
                f"it cannot be verified"]
    if not isinstance(store, dict):
        return [f"not a JSON object of {{name: ciphertext}} (got {type(store).__name__})"]
    problems = []
    for name in sorted(store, key=str):
        reason = _fernet_defect(store[name])
        if reason:
            problems.append(f"entry {name!r} is not Fernet ciphertext ({reason})")
    return problems


def _fernet_defect(token) -> str | None:
    if not isinstance(token, str):
        return f"a {type(token).__name__}, not a string"
    if not FERNET_TOKEN_RE.match(token):
        return "not a base64url token starting with the Fernet version prefix"
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
    except (binascii.Error, ValueError):
        return "not base64url-decodable"
    if raw[:1] != bytes([FERNET_VERSION]):
        return "wrong version byte"
    if len(raw) < FERNET_MIN_BYTES:
        return f"{len(raw)} bytes, shorter than the {FERNET_MIN_BYTES}-byte minimum"
    if (len(raw) - FERNET_FIXED_BYTES) % FERNET_BLOCK:
        return "ciphertext is not whole AES blocks"
    return None


def shown(rel: str) -> str:
    """A path fit to be printed and kept: a credential in it replaced by its
    rule, everything a terminal or a line of text would act on escaped."""
    raw = rel.encode("utf-8", "surrogateescape")
    out, cursor = b"", 0
    for start, end, name in _spans(raw):
        if start < cursor:
            continue
        out += raw[cursor:start] + b"[" + name.encode("ascii") + b"]"
        cursor = end
    text = (out + raw[cursor:]).decode("utf-8", "replace")
    return "".join(ch if ch == " " or ch.isprintable() else ch.encode("unicode_escape").decode("ascii") for ch in text)


def rules_hit(root: Path, rel: str) -> list:
    """The rules one path breaks, by its name or its content. Raises OSError."""
    raw = rel.encode("utf-8", "surrogateescape")
    rules = [name for _, _, name in _spans(raw)]
    by_name = name_rule(rel)
    if by_name:
        rules.append(by_name)
    path = root / rel
    if path.is_file() and not path.is_symlink():
        data = path.read_bytes()
        if rel.partition("/")[2] == STORE_REL_TO_BASE:
            rules += ["plain-value-in-store"] if store_problems(data) else []
        elif not is_binary(data):
            rules += [name for _, name in content_hits(data)]
    elif not path.is_symlink():
        return []    # a deletion takes nothing anywhere
    return list(dict.fromkeys(rules))


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(description="Name the files that carry a credential, never the credential.")
    sub = parser.add_subparsers(dest="action", required=True)
    scan = sub.add_parser("scan")
    scan.add_argument("--paths-from", required=True, choices=["-"], help="paths on stdin, one per line")
    parser.parse_args(argv)
    unread = 0
    for raw in sys.stdin.buffer.read().split(b"\n"):
        rel = raw.rstrip(b"\r").decode("utf-8", "surrogateescape")
        if not rel:
            continue
        try:
            emit_lines(f"{rule}\t{shown(rel)}" for rule in rules_hit(Path("."), rel))
        except OSError as exc:
            unread += 1
            print(f"secret_rules: cannot read {shown(rel)} ({exc.strerror or type(exc).__name__})", file=sys.stderr)
    return 1 if unread else 0


if __name__ == "__main__":
    configure_std_streams()
    sys.exit(main())
