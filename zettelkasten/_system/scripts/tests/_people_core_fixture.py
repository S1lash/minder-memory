"""Synthetic base and command runner shared by the `people_core.py` tests.

Every base lives in a `TemporaryDirectory`; every name is invented. The core
runs as a real command in a subprocess, the way its callers run it.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import tests._fixture  # noqa: F401  (puts scripts/ on sys.path)
import people_lib as pl  # type: ignore

SCRIPTS = Path(__file__).resolve().parents[1]
CORE = SCRIPTS / "people_core.py"

REG = "3_resources/people/PEOPLE.md"
BUFFER = "_system/state/people-candidates.jsonl"
JOURNAL = "_system/state/people-resolutions.jsonl"

OWNER = "ivan-owner-example"
FOREMAN = "sasha-foreman-example"
FRONTEND = "sasha-frontend-example"

X = "cand-20260911-1a2b3c4d-sasha-1"
Y = "cand-20260911-1a2b3c4d-sasha-2"
NOTE = "_records/meetings/20260911-meeting-example-renovation-sync.md"
NOTE_ID = "20260911-meeting-example-renovation-sync"
FRONTEND_NOTE = "_records/meetings/20260901-meeting-example-frontend.md"
FOREMAN_NOTE = "_records/meetings/20260815-meeting-example-foreman.md"

DONE = lambda root: SimpleNamespace(done=True, registry_converted=True)  # noqa: E731

TEMPLATE = """# Person Profile Template

```markdown
---
id: {id}
name: "{name}"
role: {role}
org: {org}
aliases: []
origin: {origin}
audience_tags: []
is_sensitive: {is_sensitive}
tags:
  - person/{id}
  - org/{org}
  - role/{role}
---

# {name}

**Role:** {role_line}

## Контекст

{context}

## Мои наблюдения

_(заполняется вручную)_

## Упоминания

```
"""

REGISTRY = f"""# People Registry

## Owner

| ID | Name | Role | Profile |
|---|---|---|---|
| {OWNER} | Ivan Owner | owner | [[{OWNER}]] |

## People

| ID | Name | Role | Org | Profile | Mentions | Last |
|---|---|---|---|---|---|---|
| {FOREMAN} | Саша Прорабов | foreman | renovation-example | [[{FOREMAN}]] | 1 | 2026-08-15 |
| {FRONTEND} | Саша Фронтендов | frontend | example-org | [[{FRONTEND}]] | 1 | 2026-09-01 |

## Removed

| Old ID | Kind | Successor | Date | Reason |
|---|---|---|---|---|

## Stale People

| ID | Name | Role | Org | Profile | Mentions | Last | Reason |
|---|---|---|---|---|---|---|---|
"""


def profile(pid: str, name: str) -> str:
    return (f"---\nid: {pid}\nname: \"{name}\"\naliases: []\ntags:\n  - person/{pid}\n---\n\n"
            f"# {name}\n\n## Контекст\n\nКонтекст.\n\n## Упоминания\n\n- [[old-note|Старая]] — 2026-08-01\n")


def note_text(body: str, pending: tuple = (X,), people: tuple = (OWNER,), tags: tuple = ("meeting",)) -> str:
    fm = [f"id: {NOTE_ID}", "title: Встреча по ремонту", "layer: record", "kind: meeting",
          "created: 2026-09-11", "people:"] + [f"  - {p}" for p in people]
    if pending:
        fm += ["people_pending:"] + [f"  - {c}" for c in pending]
    fm += ["tags:"] + [f"  - {t}" for t in tags]
    return "---\n" + "\n".join(fm) + "\n---\n\n" + body


def occurrence(cid: str = X, files=(NOTE,), **over) -> dict:
    obj = {
        "schema": 2, "candidate_id": cid, "record_id": NOTE_ID, "record_date": "2026-09-11",
        "source": "plaud/2026-09-11T10-00-00Z", "files": list(files),
        "name_written": "Саша", "name_display": "Саша", "surname_display": None,
        "quote": "Саша обещал закончить стяжку.", "quote_origin": "transcript",
        "role_hint": "прораб", "org_hint": None, "domain": "personal", "related_people": [],
        "suggested_ids": [FOREMAN, FRONTEND], "proposed_id": FOREMAN,
        "proposal_evidence": "Речь о стяжке.", "exclude_ids": [],
        "flags": {"namesake_suspect": False, "stt_suspect": False,
                  "external_party": False, "not_person_suspect": False},
        "captured_at": "2026-09-11T23:04:38Z", "captured_by": "process", "legacy_sha1": None,
    }
    obj.update(over)
    return obj


def decision(action: str, cid=X, target=None, ts="2026-09-12T01:02:03Z", **over) -> dict:
    obj = {
        "schema": 1, "decision_id": pl.decision_id(cid, action, target, ts, 1), "ts": ts,
        "candidate_id": cid, "action": action, "target": target,
        "basis": "owner", "by": "resolve", "policy": None, "reason": None,
        "name_full_key": None, "role_conflict": None, "evidence": None,
        "edits": [], "reverses": None, "gate": None,
    }
    obj.update(over)
    return obj


def legacy_creates() -> list[dict]:
    return [decision("create", cid=None, target=pid, basis="legacy", by="backfill",
                     ts="2026-09-01T00:00:00Z") for pid in (FOREMAN, FRONTEND)]


class PeopleBase:
    def __init__(self, tmp: str, locks=("process", "lint", "resolve"), body: str | None = None):
        self.root = Path(tmp)
        self.write("5_meta/templates/person-template.md", TEMPLATE)
        self.write(REG, REGISTRY)
        self.write(f"3_resources/people/{FOREMAN}.md", profile(FOREMAN, "Саша Прорабов"))
        self.write(f"3_resources/people/{FRONTEND}.md", profile(FRONTEND, "Саша Фронтендов"))
        self.write(f"3_resources/people/{OWNER}.md", f"---\nid: {OWNER}\n---\n")
        self.write(NOTE, note_text(body if body is not None else f"Саша<!--cand:{X}--> обещал закончить стяжку.\n"))
        # Every live row has a mention, so a consistent base reports nothing.
        self.write(FRONTEND_NOTE, f"---\nid: 20260901-meeting-example-frontend\nlayer: record\n"
                                  f"created: 2026-09-01\npeople:\n  - {FRONTEND}\n---\n\nx\n")
        self.write(FOREMAN_NOTE, f"---\nid: 20260815-meeting-example-foreman\nlayer: record\n"
                                 f"created: 2026-08-15\npeople:\n  - {FOREMAN}\n---\n\nx\n")
        lock_names = {"process": ".processing.lock", "lint": ".lint.lock", "resolve": ".resolve.lock"}
        for lock in locks:
            self.write(f"_sources/{lock_names[lock]}", "")
        self.set_buffer([occurrence()])
        self.set_journal(legacy_creates())

    # files -----------------------------------------------------------------
    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)

    def read(self, rel: str) -> str:
        return (self.root / rel).read_text(encoding="utf-8")

    def snapshot(self) -> dict[str, bytes]:
        # Inputs a test hands to the core are not base state.
        return {p.relative_to(self.root).as_posix(): p.read_bytes()
                for p in sorted(self.root.rglob("*"))
                if p.is_file() and not p.relative_to(self.root).as_posix().startswith("_test_inputs/")}

    # journals ----------------------------------------------------------------
    def set_buffer(self, occurrences: list[dict]) -> None:
        self.write(BUFFER, "".join(json.dumps(o, ensure_ascii=False) + "\n" for o in occurrences))

    def set_journal(self, decisions: list[dict]) -> None:
        self.write(JOURNAL, "".join(json.dumps(d, ensure_ascii=False) + "\n" for d in decisions))

    def buffer(self) -> list[dict]:
        return pl.read_jsonl(self.root / BUFFER)

    def journal(self) -> list[dict]:
        return pl.read_jsonl(self.root / JOURNAL)

    def json_file(self, name: str, obj) -> str:
        # Inside the temporary base, so it is removed with it; no `.md`, so no
        # corpus scan ever reads it.
        path = self.root / "_test_inputs" / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(json.dumps(obj, ensure_ascii=False))
        return str(path)

    def text_file(self, name: str, text: str) -> str:
        path = self.root / "_test_inputs" / f"{name}.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        return str(path)

    # commands ------------------------------------------------------------------
    def run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(CORE), *args, "--root", str(self.root)],
                              capture_output=True, text=True, encoding="utf-8")

    def core(self, *args: str) -> tuple[int, dict]:
        proc = self.run(*args)
        out = proc.stdout.strip()
        if proc.returncode not in (0, 3, 4, 6) or not out:
            raise AssertionError(f"core {args} exit {proc.returncode}\nstdout: {proc.stdout}\nstderr: {proc.stderr}")
        return proc.returncode, json.loads(out)

    def check(self, **kw) -> dict:
        kw.setdefault("backfill_status", DONE)
        return pl.check(self.root, **kw)
