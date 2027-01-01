"""The user's own labels: DOMAINS and AUDIENCES when they can be read and when not.

A table nobody can read is an answer of its own, never an empty table: an empty one
would strip every label of the user's own from every note in one night. And a label
that is accepted is accepted by everybody: lint, the manifest, its repair, the index.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lint_scans_fixtures as lsf  # noqa: E402
import _common as common  # noqa: E402

SCRIPTS = Path(__file__).resolve().parents[1]
REPO_ROOT = SCRIPTS.parents[2]
REGISTRIES = SCRIPTS.parent / "registries"

OWN_DOMAIN, OWN_TAG = "gardening", "book-club"
OLD_DOMAIN, OLD_TAG = "sailing", "choir"
UNKNOWN = "spaceships"
REGISTRY = {"DOMAINS": ("Domain", OWN_DOMAIN), "AUDIENCES": ("Tag", OWN_TAG)}
RETIRED = {"DOMAINS": OLD_DOMAIN, "AUDIENCES": OLD_TAG}


def table(name: str, *rows: str, header: str | None = None) -> str:
    head = header or f"| {REGISTRY[name][0]} | Added | Status | Purpose | Notes |"
    return (f"# {name.title()}\n\nWords before.\n\n<!-- BEGIN extensions -->\n\n{head}\n|---|---|---|---|---|\n"
            + "".join(f"{row}\n" for row in rows) + "\n<!-- END extensions -->\n\nWords after.\n")


def good(name: str) -> str:
    return table(name, f"| {REGISTRY[name][1]} | 2026-05-02 | active | my own | — |",
                 f"| {RETIRED[name]} | 2026-01-02 | deprecated:2026-04-01 | was mine | — |")


UNUSABLE = "| мой сад | 2026-05-02 | active | mine | — |"
ENGINE_WORD = "| Work | 2026-05-02 | active | mine | — |"


def beside_a_good_one(name: str, row: str) -> bytes:
    return table(name, f"| {REGISTRY[name][1]} | 2026-05-02 | active | my own | — |", row).encode("utf-8")


def _cut(name: str) -> bytes:
    return table(name, f"| {REGISTRY[name][1]} | 2026-05-02", "| other | 2026-05-02 | active | x | — |").encode("utf-8")


def _without_bars(name: str) -> bytes:
    return table(name, f"{REGISTRY[name][1]} | 2026-05-02 | active | my own | —",
                 "| other | 2026-05-02 | active | x | — |").encode("utf-8")


def _below_the_end(name: str) -> bytes:
    end, row = "<!-- END extensions -->\n", f"| {REGISTRY[name][1]} | 2026-05-02 | active | my own | — |\n"
    return table(name).replace(end, f"{end}\n{row}").encode("utf-8")


def _words_between(name: str) -> bytes:
    return table(name, f"| {REGISTRY[name][1]} | 2026-05-02 | active | my own | — |",
                 "The next one is for the boat.").encode("utf-8")


def _swapped(name: str, label: str) -> str:
    """The table of one registry under the header of the other."""
    other = next(column for registry, (column, _) in REGISTRY.items() if registry != name)
    return table(name, f"| {label} | 2026-05-02 | active | my own | — |",
                 header=f"| {other} | Added | Status | Purpose | Notes |")


DAMAGE = {
    "missing": lambda name: None,
    "not utf-8": lambda name: good(name).encode("utf-8") + b"\xff\xfe\n",
    "no markers": lambda name: good(name).replace("<!-- BEGIN extensions -->\n", "").encode("utf-8"),
    "no end marker": lambda name: good(name).replace("<!-- END extensions -->\n", "").encode("utf-8"),
    "a cut row": _cut,
    "another header": lambda name: table(name, "| 2026-05-02 | mine | active | x | — |",
                                         header="| Added | Name | Status | Purpose | Notes |").encode("utf-8"),
    "a name nobody can use": lambda name: table(name, UNUSABLE).encode("utf-8"),
    "a row without its first bar": _without_bars,
    "a row below the end marker": _below_the_end,
    "words between the rows": _words_between,
    "the header of the other registry": lambda name: _swapped(name, REGISTRY[name][1]).encode("utf-8"),
}
# How the line begins that a question has to name.
CULPRIT = {
    "a cut row": "| {own} |", "a name nobody can use": "| мой сад |", "a row without its first bar": "{own} |",
    "a row below the end marker": "| {own} |", "words between the rows": "The next one",
}
damaged = pytest.mark.parametrize("damage", DAMAGE.values(), ids=DAMAGE.keys())
either = pytest.mark.parametrize("name", sorted(REGISTRY))


def note(domains, tags) -> str:
    return ("---\nid: 20261201-beds\ntitle: Beds\nlayer: knowledge\ncreated: 2026-12-01\nmodified: 2026-12-01\n"
            f"domains:\n{''.join(f'- {d}{chr(10)}' for d in domains)}"
            f"origin: personal\naudience_tags:\n{''.join(f'- {t}{chr(10)}' for t in tags)}"
            "is_sensitive: false\n---\n\n# Beds\n\nWater them in the evening.\n")


NOTE = "2_areas/personal/20261201-beds.md"


@pytest.fixture
def base(tmp_path) -> Path:
    root = tmp_path / "zettelkasten"
    for name in REGISTRY:
        lsf.put(root / f"_system/registries/{name}.md", good(name))
    lsf.put(root / NOTE, note([OWN_DOMAIN, "work"], [OWN_TAG]))
    shutil.copy(REGISTRIES / "CONCEPT_TYPES.md", root / "_system/registries/CONCEPT_TYPES.md")
    return root


def spoil(base: Path, name: str, damage) -> None:
    path = base / f"_system/registries/{name}.md"
    data = damage(name)
    if data is None:
        path.unlink()
    else:
        path.write_bytes(data)


def program(base: Path, script: str, *args, stdin: str | None = None,
            scripts: Path = SCRIPTS) -> subprocess.CompletedProcess:
    path = scripts / script
    assert path.is_file(), f"missing feature: _system/scripts/{script}"
    return subprocess.run([sys.executable, str(path), *map(str, args)], cwd=base, input=stdin, capture_output=True,
                          text=True, encoding="utf-8", env=lsf.clean_env(MINDER_MEMORY_BASE=str(base)))


def said(res: subprocess.CompletedProcess) -> str:
    return res.stdout + res.stderr


# --- what the reader answers ---------------------------------------------------------------


def _read(path: Path):
    assert hasattr(common, "read_extensions"), "missing feature: _common.read_extensions"
    return common.read_extensions(path)


@either
@damaged
def test_a_table_nobody_can_read_is_a_problem_and_not_an_empty_one(base, name, damage):
    spoil(base, name, damage)
    _, problem = _read(base / f"_system/registries/{name}.md")
    assert problem, "it reads as a table without rows"


@either
def test_a_good_table_has_its_names_and_no_problem(base, name):
    names, problem = _read(base / f"_system/registries/{name}.md")
    assert (set(names) - {RETIRED[name]}, bool(problem)) == ({REGISTRY[name][1]}, False)


def _loose(name: str) -> str:
    """Blank lines, spaces before the bars, colons in the rule, one more section with a table."""
    own, old = REGISTRY[name][1], RETIRED[name]
    text = table(name, f"  | {own} | 2026-05-02 | active | my own | — |  ", "",
                 f"|{old}|2026-01-02|deprecated:2026-04-01|was mine|—|")
    return text.replace("|---|---|---|---|---|", "| :--- | --- | :---: | --- | ---: |") + (
        "\n## Examples\n\n| Note | Label | Why | It | Holds |\n|---|---|---|---|---|\n| Beds | boats | a | b | c |\n")


@either
def test_a_table_written_loosely_is_no_problem(base, name):
    path = base / f"_system/registries/{name}.md"
    path.write_bytes(_loose(name).encode("utf-8"))
    names, problem = _read(path)
    assert (set(names) - {RETIRED[name]}, bool(problem)) == ({REGISTRY[name][1]}, False)
    before = (base / NOTE).read_bytes()
    _lint(base)
    assert (base / NOTE).read_bytes() == before


@either
def test_the_table_a_release_ships_is_empty_and_no_problem(name):
    names, problem = _read(REGISTRIES / f"{name}.template.md")
    assert (set(names), bool(problem)) == (set(), False)


def test_a_table_with_windows_line_ends_reads_the_same(base):
    path = base / "_system/registries/DOMAINS.md"
    path.write_bytes(good("DOMAINS").replace("\n", "\r\n").encode("utf-8"))
    names, problem = _read(path)
    assert (set(names) - {OLD_DOMAIN}, bool(problem)) == ({OWN_DOMAIN}, False)


@either
def test_a_word_of_the_engine_is_passed_over_without_a_problem(base, name):
    """The word is accepted anyway, so nothing of the user's is lost."""
    path = base / f"_system/registries/{name}.md"
    path.write_bytes(beside_a_good_one(name, ENGINE_WORD))
    names, problem = _read(path)
    assert (set(names), bool(problem)) == ({REGISTRY[name][1]}, False)


@either
def test_beside_a_name_nobody_can_use_the_good_rows_still_count(base, name):
    path = base / f"_system/registries/{name}.md"
    path.write_bytes(beside_a_good_one(name, UNUSABLE))
    names, problem = _read(path)
    assert set(names) == {REGISTRY[name][1]} and problem


def test_the_accepted_labels_are_the_engines_and_all_the_user_ever_had(base):
    """A note keeps a retired label, so whoever asks what a note may carry hears it too."""
    assert hasattr(common, "accepted_domains"), "missing feature: _common.accepted_domains"
    assert set(common.accepted_domains(base)) == set(common.ALLOWED_DOMAINS) | {OWN_DOMAIN, OLD_DOMAIN}


# --- the nightly repair of the notes ------------------------------------------------------------


def _lint(base: Path, scripts: Path = SCRIPTS) -> subprocess.CompletedProcess:
    res = program(base, "lint_concept_audit.py", "--mode", "fix", "--root", base, scripts=scripts)
    assert "Traceback" not in res.stderr, res.stderr
    return res


@either
@damaged
def test_a_night_with_a_damaged_table_changes_no_note(base, name, damage):
    spoil(base, name, damage)
    before = (base / NOTE).read_bytes()
    _lint(base)
    assert (base / NOTE).read_bytes() == before


@either
def test_only_the_field_of_the_damaged_table_is_left(base, name):
    """The other table is good, so its field is still repaired."""
    spoil(base, name, DAMAGE["no markers"])
    lsf.put(base / NOTE, note(["work", UNKNOWN], ["work", UNKNOWN]))
    _lint(base)
    text = (base / NOTE).read_text(encoding="utf-8")
    kept, repaired = text.partition("origin:")[::2] if name == "DOMAINS" else text.partition("origin:")[::-2]
    assert UNKNOWN in kept and UNKNOWN not in repaired


@either
def test_beside_a_name_nobody_can_use_only_notes_with_other_labels_are_left(base, name):
    """A label nobody knows may be the one of the spoilt row; the known ones are repaired."""
    (base / f"_system/registries/{name}.md").write_bytes(beside_a_good_one(name, UNUSABLE))
    own = REGISTRY[name][1]
    here = (lambda *labels: note(labels, ["work"])) if name == "DOMAINS" else (lambda *labels: note(["work"], labels))
    lsf.put(base / NOTE, here(own.title(), "work"))
    other = lsf.put(base / "2_areas/personal/20261202-other.md", here(own, UNKNOWN))
    before = other.read_bytes()
    _lint(base)
    assert (base / NOTE).read_text(encoding="utf-8") == here(own, "work")
    assert other.read_bytes() == before


def test_with_good_tables_an_unknown_label_goes_as_before(base):
    lsf.put(base / NOTE, note([OWN_DOMAIN, UNKNOWN, OLD_DOMAIN], [OWN_TAG, UNKNOWN, OLD_TAG]))
    res = _lint(base)
    assert (base / NOTE).read_text(encoding="utf-8") == note([OWN_DOMAIN, OLD_DOMAIN], [OWN_TAG, OLD_TAG])
    assert UNKNOWN in res.stdout


@pytest.fixture
def lint_base(tmp_path) -> lsf.LintBase:
    lint = lsf.LintBase(tmp_path).skeleton()
    for name in REGISTRY:
        lint.put(f"_system/registries/{name}.md", good(name))
    lint.put("_system/registries/CONCEPT_TYPES.md", (REGISTRIES / "CONCEPT_TYPES.md").read_text(encoding="utf-8"))
    lint.put(NOTE, note([OWN_DOMAIN], [OWN_TAG]))
    lint.commit()
    return lint


def _about(lint, name: str) -> list:
    return [i for i in lsf.open_items(lint.read(lsf.QUEUE)) if f"{name}.md" in json.dumps(i, default=str, ensure_ascii=False)]


@either
@pytest.mark.parametrize("damage", CULPRIT)
def test_a_damaged_table_is_one_question_however_many_nights(lint_base, name, damage):
    spoil(lint_base.root, name, DAMAGE[damage])
    begins = CULPRIT[damage].format(own=REGISTRY[name][1])
    line = next(n for n, text in enumerate(lint_base.read(f"_system/registries/{name}.md").splitlines(), 1)
                if text.startswith(begins))
    for _ in range(2):
        lint_base.night("--only", "A.7", "--fix")
        assert len(_about(lint_base, name)) == 1, lint_base.read(lsf.QUEUE)
    assert re.search(rf"\bline {line}\b", json.dumps(_about(lint_base, name), default=str)), "it does not say which line"


def test_good_tables_raise_no_question(lint_base):
    lint_base.put("_system/registries/DOMAINS.md", beside_a_good_one("DOMAINS", ENGINE_WORD).decode("utf-8"))
    lint_base.night("--only", "A.7", "--fix")
    assert not _about(lint_base, "DOMAINS") and not _about(lint_base, "AUDIENCES")


# --- the manifest and its repair -----------------------------------------------------------------


def _manifest(domains=(OWN_DOMAIN, "work"), tags=(OWN_TAG, "family")) -> dict:
    return {
        "batch_id": "20261201-100000", "timestamp": "2026-12-01T10:00:00Z", "format_version": "2.1",
        "processor": "minder:mem:process", "sources_processed": [],
        "records": {"created": [], "updated": []},
        "knowledge_notes": {"created": [{
            "path": NOTE, "title": "Beds", "domains": list(domains), "origin": "personal",
            "audience_tags": list(tags), "is_sensitive": False}], "updated": []},
        "hubs": {}, "concepts": {"upserts": []}, "tier1_objects": {}, "stats": {},
    }


def _emit(base: Path, *labels, scripts: Path = SCRIPTS):
    out = base / "_system/state/batches/20261201-100000-process.json"
    res = program(base, "emit_batch_manifest.py", "--output", out, "--no-deep-validate",
                  "--audiences", base / "_system/registries/AUDIENCES.md",
                  "--domains", base / "_system/registries/DOMAINS.md", stdin=json.dumps(_manifest(*labels)),
                  scripts=scripts)
    assert "Traceback" not in res.stderr, res.stderr
    assert res.returncode == 0, said(res)
    return res, json.loads(out.read_text(encoding="utf-8"))["knowledge_notes"]["created"][0]


def test_the_manifest_carries_the_users_own_labels(base):
    _, entry = _emit(base)
    assert (entry["domains"], entry["audience_tags"]) == ([OWN_DOMAIN, "work"], [OWN_TAG, "family"])


@damaged
def test_with_a_damaged_domain_table_the_manifest_keeps_the_label(base, damage):
    spoil(base, "DOMAINS", damage)
    res, entry = _emit(base)
    assert entry["domains"] == [OWN_DOMAIN, "work"]
    assert "DOMAINS.md" in res.stderr


@damaged
def test_with_a_damaged_audience_table_the_manifest_names_fewer_readers(base, damage):
    """Fewer readers is the safe side; the note itself keeps its tag."""
    before = (base / NOTE).read_bytes()
    spoil(base, "AUDIENCES", damage)
    res, entry = _emit(base)
    assert entry["audience_tags"] == ["family"]
    assert "AUDIENCES.md" in res.stderr and OWN_TAG in res.stderr
    assert (base / NOTE).read_bytes() == before


def _repair(base: Path, *labels, scripts: Path = SCRIPTS):
    broken = {**_manifest(*labels), "hubs": []}
    path = lsf.put(base / "_system/state/batches/20261201-100000-process.json", json.dumps(broken))
    before = path.read_bytes()
    res = program(base, "rewrite_manifest_violations.py", "--file", path, "--apply", "--base", base,
                  "--audiences", base / "_system/registries/AUDIENCES.md",
                  "--domains", base / "_system/registries/DOMAINS.md", "--quarantine", scripts=scripts)
    assert "Traceback" not in res.stderr, res.stderr
    return res, path.read_bytes() != before


@either
@damaged
def test_the_repair_of_old_manifests_stops_at_a_damaged_table(base, name, damage):
    spoil(base, name, damage)
    res, wrote = _repair(base)
    assert res.returncode != 0 and not wrote
    assert f"{name}.md" in said(res)


def test_the_repair_of_old_manifests_goes_on_with_good_tables(base):
    res, wrote = _repair(base)
    assert res.returncode == 0 and wrote, said(res)


# --- the index ------------------------------------------------------------------------------------


def _listed(base: Path, label: str, scripts: Path = SCRIPTS) -> bool:
    res = program(base, "render_index.py", "--dry-run", scripts=scripts)
    assert res.returncode == 0, said(res)
    section = res.stdout.partition("## By Domain")[2].partition("\n## ")[0]
    return any(part.startswith(f"{label} (") and "[[20261201-beds]]" in part for part in section.split("### "))


def test_the_index_lists_a_note_under_the_users_own_label(base):
    assert _listed(base, OWN_DOMAIN) and _listed(base, "work")


@damaged
def test_the_index_keeps_the_label_when_the_table_cannot_be_read(base, damage):
    spoil(base, "DOMAINS", damage)
    assert _listed(base, OWN_DOMAIN)


@either
def test_the_index_is_made_beside_a_registry_that_is_no_text(base, name):
    """It reads every page for links, the registries among them."""
    lsf.put(base / NOTE, note([OWN_DOMAIN, UNKNOWN], [OWN_TAG]))
    spoil(base, name, DAMAGE["not utf-8"])
    assert _listed(base, OWN_DOMAIN)
    assert _listed(base, UNKNOWN) or name == "AUDIENCES"


def test_the_index_counts_the_users_own_label_as_a_domain(base):
    out = program(base, "render_index.py", "--dry-run").stdout
    assert "domain_count: 2" in out
    assert "[[20261201-beds]]" in out.partition("## Cross-domain")[2]


# --- one answer for all four --------------------------------------------------------------------------


def _kept_by_lint(base, domains, tags, scripts):
    path = lsf.put(base / NOTE, note(domains, tags))
    _lint(base, scripts)
    head = path.read_text(encoding="utf-8").partition("domains:")[2].partition("is_sensitive:")[0]
    kept, _, kept_tags = head.partition("origin:")
    return re.findall(r"(?m)^- (.+)$", kept), re.findall(r"(?m)^- (.+)$", kept_tags)


def _kept_by_the_emitter(base, domains, tags, scripts):
    entry = _emit(base, domains, tags, scripts=scripts)[1]
    return entry["domains"], entry["audience_tags"]


def _kept_by_the_repair(base, domains, tags, scripts):
    res, wrote = _repair(base, domains, tags, scripts=scripts)
    assert res.returncode == 0 and wrote, said(res)
    path = base / "_system/state/batches/20261201-100000-process.json"
    entry = json.loads(path.read_text(encoding="utf-8"))["knowledge_notes"]["created"][0]
    return entry["domains"], entry["audience_tags"]


def _kept_by_the_index(base, domains, tags, scripts):
    lsf.put(base / NOTE, note(domains, tags))
    return [d for d in domains if _listed(base, d, scripts)], None


PROGRAMS = {"lint": _kept_by_lint, "emitter": _kept_by_the_emitter, "repair": _kept_by_the_repair,
            "index": _kept_by_the_index}
every_program = pytest.mark.parametrize("kept_by", PROGRAMS.values(), ids=PROGRAMS.keys())


@every_program
def test_a_retired_label_stays_and_an_unknown_one_goes(base, kept_by):
    domains, tags = kept_by(base, ["work", OWN_DOMAIN, OLD_DOMAIN, UNKNOWN], ["family", OWN_TAG, OLD_TAG, UNKNOWN],
                            SCRIPTS)
    assert domains == ["work", OWN_DOMAIN, OLD_DOMAIN]
    assert tags in (None, ["family", OWN_TAG, OLD_TAG])


@every_program
def test_every_program_asks_the_one_function(base, tmp_path, kept_by):
    """Told there that one more word is accepted, each of them accepts it."""
    scripts = tmp_path / "engine/zettelkasten/_system/scripts"
    skip = shutil.ignore_patterns("tests", "__pycache__")
    shutil.copytree(SCRIPTS, scripts, ignore=skip)
    shutil.copytree(REPO_ROOT / "scripts/lib", tmp_path / "engine/scripts/lib", ignore=skip)
    lsf.put(scripts.parent / "registries/CONCEPT_TYPES.md", (REGISTRIES / "CONCEPT_TYPES.md").read_text(encoding="utf-8"))
    with open(scripts / "_common.py", "a", encoding="utf-8", newline="\n") as handle:
        handle.write("\n\n_one_answer = accepted_domains\n\n\ndef accepted_domains(*args, **kw):\n"
                     f"    return frozenset(_one_answer(*args, **kw)) | {{{UNKNOWN!r}}}\n")
    assert kept_by(base, ["work", UNKNOWN, "teapots"], ["family"], scripts)[0] == ["work", UNKNOWN]


# --- a new label ------------------------------------------------------------------------------------


def _add(base: Path, name: str, label: str, *more) -> subprocess.CompletedProcess:
    return program(base, "add_extension.py", "--base", base, "--registry", name.lower(), "--name", label,
                   "--purpose", "the beds behind the house", *more)


@either
def test_an_approved_label_gets_its_row_and_goes_back_into_its_note(base, name):
    registry = base / f"_system/registries/{name}.md"
    before = registry.read_text(encoding="utf-8")
    lsf.put(base / NOTE, note(["work"], ["work"]))
    res = _add(base, name, "beekeeping", "--note", NOTE)
    assert res.returncode == 0, said(res)
    after = registry.read_text(encoding="utf-8")
    added = [line for line in after.splitlines() if line not in before.splitlines()]
    assert len(added) == 1 and "beekeeping" in added[0] and "active" in added[0]
    assert [line for line in after.splitlines() if line not in added] == before.splitlines(), "a row was changed"
    assert "beekeeping" in _read(registry)[0]
    text = (base / NOTE).read_text(encoding="utf-8")
    field = text.partition("origin:")[0 if name == "DOMAINS" else 2]
    assert "- beekeeping\n" in field and "- work\n" in field, "the label is not back in its note"
    # The night after leaves it there.
    kept = (base / NOTE).read_bytes()
    _lint(base)
    assert (base / NOTE).read_bytes() == kept


def test_the_first_label_takes_the_place_of_no_row(base):
    """A release ships one row that says there are none yet."""
    path = base / "_system/registries/DOMAINS.md"
    shutil.copy(REGISTRIES / "DOMAINS.template.md", path)
    assert _add(base, "DOMAINS", "beekeeping").returncode == 0
    assert _read(path) [0] and set(_read(path)[0]) == {"beekeeping"}


@pytest.mark.parametrize("label", ["work", "Work", "work_", OWN_DOMAIN, OLD_DOMAIN, "два слова", "x", "a" * 33, "a|b"])
def test_a_label_that_is_taken_or_misspelt_is_refused(base, label):
    before = lsf.tree(base)
    res = _add(base, "DOMAINS", label, "--note", NOTE)
    assert res.returncode == 1, said(res)
    assert lsf.tree(base) == before


def test_a_retired_audience_is_not_offered_again(base):
    before = lsf.tree(base)
    assert _add(base, "AUDIENCES", OLD_TAG, "--note", NOTE).returncode == 1
    assert lsf.tree(base) == before


@pytest.mark.parametrize("damage", ["a cut row", "a row without its first bar", "a row below the end marker",
                                    "words between the rows"])
def test_nothing_is_added_to_a_table_nobody_can_read(base, damage):
    spoil(base, "DOMAINS", DAMAGE[damage])
    before = lsf.tree(base)
    assert _add(base, "DOMAINS", "beekeeping", "--note", NOTE).returncode != 0
    assert lsf.tree(base) == before


@pytest.mark.parametrize("value", ['""', "0", "false", "{}", "work"])
@either
def test_a_note_whose_field_is_no_list_is_refused_before_anything_changes(base, name, value):
    field = "domains" if name == "DOMAINS" else "audience_tags"
    lsf.put(base / NOTE, f"---\nid: 20261201-beds\n{field}: {value}\n---\n\n# Beds\n")
    before = lsf.tree(base)
    res = _add(base, name, "beekeeping", "--note", NOTE)
    assert res.returncode != 0, said(res)
    assert lsf.tree(base) == before


@pytest.mark.parametrize("line", ["domains: []\n", "domains:\n", ""], ids=["empty", "bare", "no field"])
def test_a_note_without_a_label_gets_its_first(base, line):
    lsf.put(base / NOTE, f"---\nid: 20261201-beds\n{line}---\n\n# Beds\n")
    res = _add(base, "DOMAINS", "beekeeping", "--note", NOTE)
    assert res.returncode == 0, said(res)
    assert "- beekeeping\n" in (base / NOTE).read_text(encoding="utf-8")
    assert "beekeeping" in _read(base / "_system/registries/DOMAINS.md")[0]


# A disk that takes a file only so many times. A write is an open for writing or a rename
# onto the name, whichever way the program goes.
_FULL_DISK = '''
import json, os, sys
_left = json.loads(os.environ["TAKES"])
def _look(event, args):
    if event == "open":
        if not isinstance(args[2], int) or not args[2] & (os.O_WRONLY | os.O_RDWR):
            return
        name = os.path.basename(os.fsdecode(args[0])) if isinstance(args[0], (str, bytes)) else ""
    elif event == "os.rename":
        name = os.path.basename(os.fsdecode(args[1]))
    else:
        return
    if name in _left:
        if _left[name] <= 0:
            raise PermissionError(13, "the test refuses this write", name)
        _left[name] -= 1
sys.addaudithook(_look)
'''


def _add_on_a_full_disk(base: Path, tmp_path: Path, **takes) -> subprocess.CompletedProcess:
    names = {"registry": "DOMAINS.md", "note": Path(NOTE).name}
    lsf.put(tmp_path / "hook/sitecustomize.py", _FULL_DISK)
    env = lsf.clean_env(PYTHONPATH=str(tmp_path / "hook"), TAKES=json.dumps({names[k]: n for k, n in takes.items()}))
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "add_extension.py"), "--base", str(base), "--registry", "domains", "--name",
         "beekeeping", "--purpose", "the beds behind the house", "--note", NOTE],
        cwd=base, capture_output=True, text=True, encoding="utf-8", env=env)


@pytest.mark.parametrize("refused", ["note", "registry"])
def test_a_label_whose_second_write_fails_is_not_added_at_all(base, tmp_path, refused):
    before = lsf.tree(base)
    res = _add_on_a_full_disk(base, tmp_path, **{refused: 0})
    assert res.returncode != 0 and "Traceback" not in res.stderr, said(res)
    assert lsf.changed(before, lsf.tree(base)) == set(), "half of it stayed"
    assert "DOMAINS.md" in said(res) and Path(NOTE).name in said(res), f"it does not say how both files are: {said(res)}"
    # Nothing of the attempt stands in the way of the next one.
    again = _add(base, "DOMAINS", "beekeeping", "--note", NOTE)
    assert again.returncode == 0, said(again)


@pytest.mark.parametrize("takes", [{"registry": 1, "note": 0}, {"registry": 0, "note": 1}],
                         ids=["the row stays", "the label stays"])
def test_what_could_not_be_put_back_is_said(base, tmp_path, takes):
    before = lsf.tree(base)
    res = _add_on_a_full_disk(base, tmp_path, **takes)
    assert res.returncode != 0 and "Traceback" not in res.stderr, said(res)
    for left in lsf.changed(before, lsf.tree(base)):
        assert Path(left).name in said(res), f"{left} is changed, and nobody is told: {said(res)}"
        assert "nothing added" not in said(res)


def _link(path: Path, target: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.symlink_to(target)
    except OSError:
        pytest.skip("no symbolic links here")
    return path


def _moved_away(base: Path, registry: Path) -> str:
    """The registry is a link itself, and the note is the file behind it."""
    real = base / "3_resources/table.md"
    real.parent.mkdir(parents=True, exist_ok=True)
    registry.rename(real)
    _link(registry, real)
    return "3_resources/table.md"


BY_WAY_OF = {
    "its name": lambda base, registry: registry.relative_to(base).as_posix(),
    "a detour": lambda base, registry: f"_system/../{registry.relative_to(base).as_posix()}",
    "the whole path": lambda base, registry: str(registry),
    "a link": lambda base, registry: _link(base / "3_resources/link.md", registry).relative_to(base).as_posix(),
    "the file behind a link": _moved_away,
}


@pytest.mark.parametrize("way", BY_WAY_OF.values(), ids=BY_WAY_OF.keys())
@either
def test_the_registry_is_not_a_note_to_carry_the_label(base, name, way):
    """It has a frontmatter too, so the second write would take the new row away."""
    registry = lsf.put(base / f"_system/registries/{name}.md", f"---\nid: labels\n---\n\n{good(name)}")
    asked = way(base, registry)
    before = lsf.tree(base)
    res = _add(base, name, "beekeeping", "--note", asked)
    assert res.returncode != 0 and "Traceback" not in res.stderr, said(res)
    assert lsf.tree(base) == before


def test_a_note_that_only_shares_the_name_of_the_registry_gets_its_label(base):
    lsf.put(base / "1_projects/DOMAINS.md", note(["work"], ["work"]))
    res = _add(base, "DOMAINS", "beekeeping", "--note", "1_projects/DOMAINS.md")
    assert res.returncode == 0, said(res)
    assert "- beekeeping\n" in (base / "1_projects/DOMAINS.md").read_text(encoding="utf-8")
    assert "beekeeping" in _read(base / "_system/registries/DOMAINS.md")[0]


def test_an_audience_under_the_header_of_the_domains_is_not_taken_for_a_domain(base):
    """`health` is a word of the engine there and a label of the user's here."""
    spoil(base, "AUDIENCES", lambda name: _swapped(name, "health").encode("utf-8"))
    lsf.put(base / NOTE, note(["work"], ["health"]))
    before = (base / NOTE).read_bytes()
    _lint(base)
    assert (base / NOTE).read_bytes() == before


@pytest.mark.parametrize("swapped", [True, False])
def test_a_registry_under_another_name_is_read_for_what_it_was_given_as(base, swapped):
    text = _swapped("AUDIENCES", "health") if swapped else table("AUDIENCES", "| health | 2026-05-02 | active | x | — |")
    mine = lsf.put(base / "_system/registries/mine.md", text)
    out = base / "_system/state/batches/20261201-100000-process.json"
    res = program(base, "emit_batch_manifest.py", "--output", out, "--no-deep-validate", "--audiences", mine,
                  "--domains", base / "_system/registries/DOMAINS.md",
                  stdin=json.dumps(_manifest(["work"], ["health", "family"])))
    assert res.returncode == 0, said(res)
    entry = json.loads(out.read_text(encoding="utf-8"))["knowledge_notes"]["created"][0]
    assert entry["audience_tags"] == (["family"] if swapped else ["health", "family"])
    assert ("mine.md" in res.stderr) is swapped, res.stderr


# --- a principle takes a word of the engine only ------------------------------------------------------


STATES = {"a good table": good, "a table nobody can read": DAMAGE["no markers"], "no table": DAMAGE["missing"],
          "a spoilt row": DAMAGE["a name nobody can use"]}


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("given,kept", [(OWN_DOMAIN, None), (OLD_DOMAIN, None), (UNKNOWN, None), ("work", "work"),
                                        ("ai_interaction", "ai-interaction")])
def test_the_domain_of_a_principle_is_one_of_the_engines(base, state, given, kept):
    data = STATES[state]("DOMAINS")
    spoil(base, "DOMAINS", lambda name: data.encode("utf-8") if isinstance(data, str) else data)
    manifest = {**_manifest(), "constitution": {"principles": {
        "upserts": [{"id": "axiom-work-001", "domain": given}], "archived": [], "superseded": []}}}
    out = base / "_system/state/batches/20261201-100000-process.json"
    res = program(base, "emit_batch_manifest.py", "--output", out, "--no-deep-validate",
                  "--audiences", base / "_system/registries/AUDIENCES.md",
                  "--domains", base / "_system/registries/DOMAINS.md", stdin=json.dumps(manifest))
    assert res.returncode == 0, said(res)
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["constitution"]["principles"]["upserts"][0].get("domain") == kept
    # The plural field of a note keeps the user's own label in every state.
    assert written["knowledge_notes"]["created"][0]["domains"] == [OWN_DOMAIN, "work"]


@pytest.mark.parametrize("given,kept", [(OWN_DOMAIN, None), ("work", "work")])
def test_the_repair_of_old_manifests_holds_a_principle_to_them_too(base, given, kept):
    broken = {**_manifest(), "hubs": [], "constitution": {"principles": {
        "upserts": [{"id": "axiom-work-001", "domain": given}], "archived": [], "superseded": []}}}
    path = lsf.put(base / "_system/state/batches/20261201-100000-process.json", json.dumps(broken))
    res = program(base, "rewrite_manifest_violations.py", "--file", path, "--apply", "--base", base,
                  "--audiences", base / "_system/registries/AUDIENCES.md",
                  "--domains", base / "_system/registries/DOMAINS.md")
    assert "Traceback" not in res.stderr, res.stderr
    written = json.loads(path.read_text(encoding="utf-8"))
    changed = written["constitution"]["principles"]["upserts"][0].get("domain")
    if kept:
        assert changed == kept and isinstance(written["hubs"], dict), said(res)
    else:
        # Without a domain a principle is no valid entry, so the file may be left for a person.
        assert changed is None or (res.returncode != 0 and written == broken), said(res)


# --- the vocabulary has one home --------------------------------------------------------------------


def _vocabulary(tmp_path: Path, edit=None) -> subprocess.CompletedProcess:
    root = tmp_path / "tree"
    for rel in ("scripts", "zettelkasten/_system/scripts", "zettelkasten/_system/registries"):
        shutil.copytree(REPO_ROOT / rel, root / rel, ignore=shutil.ignore_patterns("tests", "__pycache__", "lenses"))
    shutil.copy(REPO_ROOT / ".engine-manifest.yml", root / ".engine-manifest.yml")
    if edit:
        path = root / "zettelkasten/_system/registries/DOMAINS.template.md"
        text = path.read_text(encoding="utf-8")
        assert edit[0] in text
        lsf.put(path, text.replace(*edit, 1))
    return subprocess.run([sys.executable, str(root / "scripts/check_registries.py"), "--root", str(root),
                           "--rule", "domains"], capture_output=True, text=True, encoding="utf-8")


def test_the_words_of_the_program_are_the_words_of_the_registry(tmp_path):
    res = _vocabulary(tmp_path)
    assert res.returncode == 0, said(res)


@pytest.mark.parametrize("edit,named", [
    (("| `time` |", "| `seasons` |"), "seasons"),
    (("| `money` | ", "| `money` | x | x |\n| `boats` | "), "boats"),
])
def test_a_word_only_one_of_them_has_is_red(tmp_path, edit, named):
    res = _vocabulary(tmp_path, edit)
    assert res.returncode == 1 and named in said(res), said(res)
