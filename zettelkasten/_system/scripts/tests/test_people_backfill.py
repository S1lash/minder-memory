"""`people_backfill.py` (SDD §16): stages B1–B6, `status`, the order of `--stage all`,
resume after an interruption. E12, E22, E23, E25; answers Q-S6-1 and Q-S6-2.

Every name is invented; each base is a synthetic `TemporaryDirectory`.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests._people_core_fixture import (  # type: ignore
    BUFFER, FOREMAN, FRONTEND, JOURNAL, NOTE, NOTE_ID, OWNER, REG, X,
    PeopleBase, legacy_creates, note_text, occurrence,
)
import people_backfill as pb  # type: ignore
import people_lib as pl  # type: ignore

SCRIPT = Path(__file__).resolve().parents[1] / "people_backfill.py"
DERIVED = "2_areas/work/renovation-plan.md"
WEEKLY = "_system/state/lint-context/weekly"
QUEUE = "_system/state/CLARIFICATIONS.md"
ARCHIVE = "_system/state/CLARIFICATIONS_ARCHIVE.md"
SOURCE = "plaud/2026-09-11T10:00:00Z"


def legacy_line(name="Петя", cid="cand-20260911-petya-01", quote="Петя привёз плитку.", **over) -> dict:
    obj = {"candidate_id": cid, "date": "2026-09-11", "captured_at": "2026-09-11T23:00:00Z",
           "name_as_transcribed": name, "source": SOURCE, "note_id": NOTE_ID, "quote": quote,
           "role_hint": None, "related_people": [], "suggested_id": None,
           "high_importance_hint": False, "captured_by": "minder:mem:process"}
    obj.update(over)
    return obj


def dumps(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def sha1(obj: dict) -> str:
    return hashlib.sha1(dumps(obj).encode("utf-8")).hexdigest()


class BackfillBase(PeopleBase):
    """A base as the old pipeline left it: schema-1 buffer lines, weekly archives,
    no occurrence of its own and a derived note of the record."""

    def __init__(self, tmp: str, body: str = "Петя привёз плитку, Саша проверил.\n"):
        super().__init__(tmp, body=body)
        self.write(NOTE, note_text(body, pending=(), people=(OWNER, FOREMAN))
                   .replace("created: 2026-09-11\n", f"created: 2026-09-11\nsource: {SOURCE}\n", 1))
        self.write(DERIVED, f"---\nid: renovation-plan\nlayer: knowledge\ncreated: 2026-09-12\n"
                            f"extracted_from: {NOTE_ID}\n---\n\nПлан. Петя привозит плитку.\n")
        self.set_buffer([])

    def legacy_buffer(self, rows: list[dict]) -> None:
        self.write(BUFFER, "".join(dumps(r) + "\n" for r in rows))

    def weekly(self, name: str, rows: list[dict]) -> None:
        self.write(f"{WEEKLY}/{name}", "".join(dumps(r) + "\n" for r in rows))

    def schema2(self) -> list[dict]:
        return [o for o in self.buffer() if o.get("schema") == 2]

    def backfill(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), *args, "--root", str(self.root)],
                              capture_output=True, text=True, encoding="utf-8")

    def core_backfill(self, *args: str) -> dict:
        proc = self.backfill(*args)
        if proc.returncode not in (0, 3, 4, 6) or not proc.stdout.strip():
            raise AssertionError(f"backfill {args}: exit {proc.returncode}\n{proc.stdout}\n{proc.stderr}")
        return json.loads(proc.stdout)

    def stage(self, name: str) -> dict:
        proc = self.backfill("run", "--stage", name, "--lock", "lint")
        if proc.returncode != 0:
            raise AssertionError(f"run {name}: exit {proc.returncode}\n{proc.stdout}\n{proc.stderr}")
        return json.loads(proc.stdout)

    def status(self) -> dict:
        proc = self.backfill("status", "--json")
        return json.loads(proc.stdout)


class StatusTests(unittest.TestCase):
    def test_backfill_status_empty_base(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            out = json.loads(subprocess.run([sys.executable, str(SCRIPT), "status", "--json", "--root", str(b.root)],
                                            capture_output=True, text=True, encoding="utf-8").stdout)
            self.assertTrue(out["done"], out)
            self.assertEqual({k: v["undone"] for k, v in out["stages"].items()},
                             {"B1": 0, "B2": 0, "B3": 0, "B4": 0, "B5": 0, "B6": 0})
            proc = subprocess.run([sys.executable, str(SCRIPT), "status", "--require-done", "--root", str(b.root)],
                                  capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue(pb.status(b.root).done)

    def test_status_counts_what_is_left(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.legacy_buffer([legacy_line()])
            out = b.status()
            self.assertFalse(out["done"])
            self.assertEqual(out["stages"]["B1"], {"total": 1, "undone": 1})
            proc = b.backfill("status", "--require-done")
            self.assertEqual(proc.returncode, 1)

    def test_run_requires_the_lint_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            (b.root / "_sources/.lint.lock").unlink()
            self.assertEqual(b.backfill("run", "--stage", "B1", "--lock", "lint").returncode, 3)

    def test_check_reads_the_backfill_status_from_the_module(self):
        self.assertIs(pl._default_backfill_status(), pb.status)


class B1Tests(unittest.TestCase):
    def test_standard_rows_move_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            row = legacy_line(role_hint="плиточник", related_people=[FOREMAN], suggested_id=FRONTEND)
            b.legacy_buffer([row])
            b.weekly("2026-W37-people-candidates-archived.jsonl", [row])   # the same line archived
            b.stage("B1")
            [occ] = b.schema2()
            self.assertEqual(pl.validate_occurrence(occ), [])
            self.assertEqual(
                {k: occ[k] for k in ("candidate_id", "record_id", "record_date", "source", "files", "name_written",
                                     "name_display", "surname_display", "quote", "quote_origin", "role_hint",
                                     "related_people", "suggested_ids", "captured_at", "captured_by", "legacy_sha1")},
                {"candidate_id": "cand-20260911-petya-01", "record_id": NOTE_ID, "record_date": "2026-09-11",
                 "source": "plaud/2026-09-11T10-00-00Z", "files": [NOTE, DERIVED], "name_written": "Петя",
                 "name_display": "Петя", "surname_display": None, "quote": "Петя привёз плитку.",
                 "quote_origin": "transcript", "role_hint": "плиточник", "related_people": [FOREMAN],
                 "suggested_ids": [FRONTEND], "captured_at": "2026-09-11T23:00:00Z", "captured_by": "backfill",
                 "legacy_sha1": sha1(row)})
            before = b.snapshot()
            b.stage("B1")
            self.assertEqual(b.snapshot(), before)

    def test_name_with_surname_and_parenthesis(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.legacy_buffer([legacy_line(name="Петя Плиткин (плиточник)", quote="Петя Плиткин привёз плитку.")])
            b.stage("B1")
            [occ] = b.schema2()
            self.assertEqual((occ["name_display"], occ["surname_display"]), ("Петя Плиткин", "Плиткин"))

    def test_backfill_b1_reopens_stale_dismissals(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            stale = legacy_line(cid="cand-20260911-petya-02", dismissal_reason="stale-single-mention-90d")
            other = legacy_line(name="Вася", cid="cand-20260911-vasya-01", quote="Вася звонил.",
                                dismissal_reason="duplicate of an earlier mention")
            b.weekly("2026-W31-people-candidates-dismissed.jsonl", [stale, other])
            b.stage("B1")
            decisions = {d["candidate_id"]: d for d in b.journal() if d["candidate_id"]}
            self.assertNotIn("cand-20260911-petya-02", decisions)
            d = decisions["cand-20260911-vasya-01"]
            self.assertEqual((d["action"], d["basis"], d["by"], d["reason"], d["edits"]),
                             ("dismiss", "legacy", "backfill", "one_off", []))

    def test_owner_identified_dismissal_attaches(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.write(DERIVED, b.read(DERIVED).replace("Петя", "Саша"))  # a note is linked where it names the person
            known = legacy_line(name="Саша", cid="cand-20260911-sasha-01", quote="Саша проверил.",
                                dismissal_reason=f"merged-into:{FOREMAN} (owner-confirmed — same person)")
            unknown = legacy_line(cid="cand-20260911-petya-03",
                                  dismissal_reason="merged-into:nobody-example (owner-confirmed)")
            b.weekly("2026-W35-people-candidates-dismissed.jsonl", [known, unknown])
            b.stage("B1")
            decisions = {d["candidate_id"]: d for d in b.journal() if d["candidate_id"]}
            attach = decisions["cand-20260911-sasha-01"]
            self.assertEqual((attach["action"], attach["target"], attach["basis"], attach["by"]),
                             ("attach", FOREMAN, "legacy", "backfill"))
            self.assertEqual(sorted((e["kind"], e["path"], e["item"]) for e in attach["edits"]),
                             [("fm-add", DERIVED, f"person/{FOREMAN}"), ("fm-add", DERIVED, FOREMAN),
                              ("fm-add", NOTE, f"person/{FOREMAN}")])
            self.assertEqual(decisions["cand-20260911-petya-03"]["action"], "dismiss")
            self.assertEqual(b.check().get("decision-not-applied"), None)

    def test_rows_of_older_shapes_move_by_their_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.write(DERIVED, b.read(DERIVED).replace("Петя привозит", "Петя и Вася привозят"))
            by_note = {"date": "2026-09-11", "name": "Петя", "note_id": NOTE_ID, "quote": "Петя привёз плитку.",
                       "role_hint": None, "source": SOURCE}
            by_transcript = {"batch": "20260911-230000", "context": "Обсуждали, что Вася заедет.",
                             "date": "2026-09-11", "reason": "bare name", "slug": "vasya",
                             "transcript": f"_sources/processed/{SOURCE}/transcript.md"}
            b.weekly("2026-W22-people-candidates-archived.jsonl", [by_note, by_transcript])
            b.stage("B1")
            occs = {o["name_written"]: o for o in b.schema2()}
            self.assertEqual(set(occs), {"Петя", "vasya"})
            for occ in occs.values():
                self.assertEqual(pl.validate_occurrence(occ), [])
                self.assertRegex(occ["candidate_id"], pl.NEW_RE.pattern)
                self.assertEqual((occ["record_id"], occ["files"]), (NOTE_ID, [NOTE, DERIVED]))
            self.assertEqual((occs["Петя"]["quote_origin"], occs["vasya"]["quote_origin"]), ("transcript", "summary"))
            self.assertEqual(occs["vasya"]["quote"], "Обсуждали, что Вася заедет.")
            self.assertEqual(occs["vasya"]["source"], "plaud/2026-09-11T10-00-00Z")

    def test_backfill_resume_after_interrupt(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as tmp2:
            rows = [legacy_line(), legacy_line(name="Вася", cid="cand-20260911-vasya-01", quote="Вася звонил."),
                    legacy_line(name="Коля", cid="cand-20260911-kolya-01", quote="Коля ушёл.")]
            b, reference = BackfillBase(tmp), BackfillBase(tmp2)
            for base in (b, reference):
                base.legacy_buffer(rows)
            reference.stage("B1")
            real = pl.append_jsonl
            calls = {"n": 0}

            def killed_after_first(path, obj):
                calls["n"] += 1
                if calls["n"] > 1:
                    raise RuntimeError("killed")
                return real(path, obj)

            with mock.patch.object(pb.pl, "append_jsonl", side_effect=killed_after_first):
                with self.assertRaises(RuntimeError):
                    pb.run(b.root, "B1")
            self.assertEqual(len(b.schema2()), 1)
            b.stage("B1")
            strip = lambda occs: sorted((o["candidate_id"], o["legacy_sha1"]) for o in occs)  # noqa: E731
            self.assertEqual(strip(b.schema2()), strip(reference.schema2()))


class B2B3Tests(unittest.TestCase):
    def test_b2_proposes_the_one_person_of_the_record_for_a_bare_name(self):
        # The person in `people:` may stand for another mention of the same record:
        # a bare name is a proposal for lint C.2 item 5, never an attach.
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.legacy_buffer([legacy_line(name="Саша", cid="cand-20260911-sasha-01", quote="Саша проверил.")])
            b.stage("B1")
            files = {rel: b.read(rel) for rel in (NOTE, DERIVED)}
            b.stage("B2")
            [d] = [d for d in b.journal() if d["candidate_id"] == "cand-20260911-sasha-01"]
            self.assertEqual((d["action"], d["target"], d["basis"], d["by"], d["edits"], d["evidence"]),
                             ("propose", FOREMAN, "legacy", "backfill", [],
                              "единственный человек с этим именем в people: записи"))
            self.assertEqual({rel: b.read(rel) for rel in files}, files)
            self.assertEqual(b.core("state", "--candidate", "cand-20260911-sasha-01", "--json")[1]
                             ["candidates"]["cand-20260911-sasha-01"]["state"], "OPEN")
            self.assertEqual(b.status()["stages"]["B2"]["undone"], 0)
            before = b.snapshot()
            b.stage("B2")
            self.assertEqual(b.snapshot(), before)

    def test_b2_leaves_an_unrecognised_name_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.legacy_buffer([legacy_line()])
            b.stage("B1")
            b.stage("B2")
            self.assertEqual([d for d in b.journal() if d["candidate_id"]], [])
            self.assertEqual(b.status()["stages"]["B2"]["undone"], 0)

    def _petya(self, tmp, body):
        b = BackfillBase(tmp, body=body)
        b.legacy_buffer([legacy_line()])
        b.write(DERIVED, b.read(DERIVED).replace("Петя", "Кто-то"))
        for stage in ("B1", "B2", "B3"):
            b.stage(stage)
        return b

    def test_b3_one_bare_name_never_signs_two_full_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self._petya(tmp, "Петя Паркетников привёз плитку. Петя Кровельщиков спорил. Петя уехал.\n")
            token = "<!--cand:cand-20260911-petya-01-->"
            self.assertIn(f"Петя Паркетников привёз плитку. Петя Кровельщиков спорил. Петя{token} уехал.", b.read(NOTE))
            self.assertEqual(b.stage("B3")["placed"], 0)

    def test_b3_a_bare_name_and_a_full_one_may_be_two_people(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self._petya(tmp, "Петя Кровельщиков спорил. Петя уехал.\n")
            self.assertIn("Петя Кровельщиков спорил. Петя<!--cand:cand-20260911-petya-01--> уехал.", b.read(NOTE))

    def test_b3_the_surname_the_quote_gives_is_the_persons_own(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp, body="Петя Плиткин привёз. Петя Кровельщиков спорил. Петя уехал.\n")
            b.legacy_buffer([legacy_line(quote="Петя Плиткин привёз.")])
            b.stage("B1")
            b.stage("B3")
            token = "<!--cand:cand-20260911-petya-01-->"
            self.assertIn(f"Петя{token} Плиткин привёз. Петя Кровельщиков спорил. Петя{token} уехал.", b.read(NOTE))

    def test_b3_a_line_that_links_a_namesake_is_not_marked(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp, body=f"- Про дизайн ([[{FRONTEND}]]): Сашу повысили.\nСаша уехал.\n")
            b.legacy_buffer([legacy_line(name="Саша", quote="Саша уехал.")])
            b.stage("B1")
            b.stage("B3")
            note = b.read(NOTE)
            self.assertIn("Сашу повысили.\nСаша<!--cand:", note)

    def test_b3_an_ordinary_word_is_not_a_form_of_the_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp, body="Вера уехала. Я верю в план, но веру не теряю. С Верой решим.\n")
            b.legacy_buffer([legacy_line(name="Вера", cid="cand-20260911-vera-01", quote="Вера уехала.")])
            b.stage("B1")
            b.stage("B3")
            token = "<!--cand:cand-20260911-vera-01-->"
            self.assertIn(f"Вера{token} уехала. Я верю в план, но веру не теряю. С Верой{token} решим.", b.read(NOTE))
            self.assertEqual(b.status()["stages"]["B3"]["undone"], 0)
            self.assertEqual(b.stage("B3")["placed"], 0)

    def test_b3_a_name_written_with_a_small_letter_keeps_its_places(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp, body="Звонила мама. Маме нужен чек, с мамой решим.\n")
            b.legacy_buffer([legacy_line(name="мама", cid="cand-20260911-mama-01", quote="Звонила мама.")])
            b.stage("B1")
            b.stage("B3")
            token = "<!--cand:cand-20260911-mama-01-->"
            self.assertIn(f"Звонила мама{token}. Маме{token} нужен чек, с мамой{token} решим.", b.read(NOTE))

    def test_b3_a_quote_with_a_small_letter_only_keeps_such_places(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp, body="Слышно было: «ты за петю или просто так». Петя уехал.\n")
            b.legacy_buffer([legacy_line(quote="ты за петю или просто так")])
            b.stage("B1")
            b.stage("B3")
            token = "<!--cand:cand-20260911-petya-01-->"
            self.assertIn(f"«ты за петю{token} или просто так». Петя{token} уехал.", b.read(NOTE))

    def test_b3_one_surname_in_several_spellings_is_one_person(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self._petya(tmp, "Петя Штукатурниченко привёз. Пете Штукатуриченко верят.\n")
            self.assertEqual(b.read(NOTE).count("<!--cand:cand-20260911-petya-01-->"), 2)

    def test_b3_marks_history_unless_the_form_labels_another_person(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.write(DERIVED, f"---\nid: renovation-plan\nlayer: knowledge\ncreated: 2026-09-12\n"
                             f"extracted_from: {NOTE_ID}\n---\n\nПетя и [[{FRONTEND}|Петя]] спорили.\n")
            b.legacy_buffer([legacy_line()])
            b.stage("B1")
            b.stage("B3")
            cid = "cand-20260911-petya-01"
            note = b.read(NOTE)
            self.assertIn(f"Петя<!--cand:{cid}--> привёз плитку", note)
            self.assertIn(cid, pl.fm_items(note, "people_pending"))
            derived = b.read(DERIVED)
            self.assertNotIn("<!--cand:", derived)
            self.assertIn(cid, pl.fm_items(derived, "people_pending"))
            self.assertEqual(b.status()["stages"]["B3"]["undone"], 0)
            self.assertEqual([d for d in b.journal() if d["candidate_id"]], [])


class OverlappingFormTests(unittest.TestCase):
    """A bare name inside another candidate's already marked full name is that
    candidate's mention: no marker goes between its tokens (§19.3 acceptance)."""

    def test_b3_does_not_split_a_marked_full_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            full = "cand-20260911-1a2b3c4d-petya-plitkin-1"
            b = BackfillBase(tmp, body=f"Петя Плиткин<!--cand:{full}--> привёз плитку.\n")
            b.write(NOTE, pl.fm_add(b.read(NOTE), "people_pending", full))
            b.set_buffer([occurrence(full, name_written="Петя Плиткин", name_display="Петя Плиткин",
                                     surname_display="Плиткин", quote="Петя Плиткин привёз плитку.",
                                     proposed_id=None, proposal_evidence=None)])
            with open(b.root / BUFFER, "a", encoding="utf-8", newline="") as fh:
                fh.write(dumps(legacy_line()) + "\n")
            b.stage("B1")
            b.stage("B3")
            note = b.read(NOTE)
            self.assertIn(f"Петя Плиткин<!--cand:{full}--> привёз", note)
            self.assertIn("cand-20260911-petya-01", pl.fm_items(note, "people_pending"))
            self.assertNotIn("state-form-mismatch", b.check())
            self.assertNotIn("marker-misplaced", b.check())


class B4Tests(unittest.TestCase):
    QUEUE_TEXT = (
        "# Clarifications\n\n## Open Items\n\n"
        "## lint 2026-09-01 lint-20260901-001 (3 items — 1 people-bare-name, 1 person-identity, 1 tier-promote-suggested)\n\n"
        "### 2026-09-01 — people-bare-name: Петя\n\n**Type:** people-bare-name\n**Subject:** Петя\n"
        "**Source:** lint scan, 2 mentions\n**Aggregated quotes:**\n- 2026-09-11 — note — > Петя привёз плитку.\n\n---\n\n"
        "### 2026-09-01 — person-identity: kolya-new\n\n**Type:** person-identity\n**Subject:** kolya-new (плотник)\n"
        f"**Source:** {NOTE}\n**Quote:** > Коля сделал полку.\n\n---\n\n"
        "### 2026-09-01 — tier-promote-suggested: sasha\n\n**Type:** tier-promote-suggested\n"
        f"**Subject:** {FOREMAN}\n\n---\n\n"
        "## process 2026-09-02 batch-1 (1 item — 1 source-format-anomaly)\n\n"
        "### 2026-09-02 — source-format-anomaly: x\n\n**Type:** source-format-anomaly\n**Subject:** x\n\n---\n\n"
        "## Resolved Items\n\n"
        "### 2026-08-01 — people-bare-name: Вася\n\n**Type:** people-bare-name\n**Subject:** Вася\n"
        "**Resolution:** dismissed\n\n---\n"
    )

    def test_an_item_outside_the_two_sections_is_left_alone(self):
        """Above `## Open Items` a queue file holds its own explanation, and a
        user may keep notes of their own there. Cutting an item out of it and
        filing it in the archive with no reason breaks the Archive Contract and
        takes text that was never a question."""
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp, body="Петя привёз плитку.\n")
            manual = ("# Clarifications\n\n## How to use\n\n"
                      "### Example — people-bare-name: Имя\n\n**Type:** people-bare-name\n"
                      "**Subject:** Имя\n\n---\n\n## Open Items\n\n## Resolved Items\n")
            b.write(QUEUE, manual)
            b.write(ARCHIVE, "# Clarifications Archive\n\n## Resolved Items\n\n")
            b.stage("B4")
            self.assertEqual(b.read(QUEUE), manual)
            self.assertNotIn("**Subject:** Имя", b.read(ARCHIVE))

    def test_items_leave_the_queue_with_a_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp, body="Петя привёз плитку, Коля сделал полку.\n")
            b.write(QUEUE, self.QUEUE_TEXT)
            b.write(ARCHIVE, "# Clarifications Archive\n\n## Resolved Items\n\n")
            b.legacy_buffer([legacy_line()])
            b.stage("B1")
            b.stage("B4")
            queue = b.read(QUEUE)
            for gone in ("people-bare-name", "person-identity", "tier-promote-suggested"):
                self.assertNotIn(gone, queue)
            self.assertIn("## process 2026-09-02 batch-1 (1 item — 1 source-format-anomaly)", queue)
            self.assertNotIn("## lint 2026-09-01", queue)
            archive = b.read(ARCHIVE)
            self.assertEqual(archive.count("**Resolution-action:** superseded-by person-cluster"), 2)
            self.assertEqual(archive.count("**Resolution-action:** mechanism-removed"), 1)
            self.assertIn("**Subject:** Вася\n**Resolution:** dismissed\n", archive)
            kolya = [o for o in b.schema2() if o["name_written"].startswith("kolya")]
            self.assertEqual(len(kolya), 1)
            self.assertEqual((kolya[0]["record_id"], kolya[0]["quote"], kolya[0]["captured_by"]),
                             (NOTE_ID, "Коля сделал полку.", "backfill"))
            self.assertEqual(len([o for o in b.schema2() if o["name_display"] == "Петя"]), 1)
            self.assertEqual(b.status()["stages"]["B4"]["undone"], 0)

    def subjects(self, tmp, *subjects: str) -> tuple["BackfillBase", dict]:
        """B4 over one open `person-identity` item per subject, all of one note."""
        b = BackfillBase(tmp, body="Коля сделал полку.\n")
        items = "".join(
            f"### 2026-09-01 — person-identity: {n}\n\n**Type:** person-identity\n"
            f"**Subject:** {subject}\n**Source:** {NOTE}\n**Quote:** > Коля сделал полку.\n\n---\n\n"
            for n, subject in enumerate(subjects))
        b.write(QUEUE, f"# Clarifications\n\n## Open Items\n\n## lint 2026-09-01 r ({len(subjects)} items — x)\n\n{items}")
        b.write(ARCHIVE, "# Clarifications Archive\n\n## Resolved Items\n\n")
        return b, b.stage("B4")

    def test_a_name_is_read_out_of_the_phrase_around_it(self):
        """The old mechanism let a subject be a phrase. Taken whole, «Коля» in
        quotes became a second name beside Коля, and the buffer never forgets."""
        cases = {"«Коля»": "Коля", "`kolya-plotnik`": "kolya plotnik", "[[kolya-plotnik]]": "kolya plotnik",
                 "«Коля» — [[kolya-plotnik]] (best-guess)": "Коля",
                 "«Коля Плотников» в записи 25.09 12:30": "Коля Плотников",
                 "Коля Плотников (кандидат)": "Коля Плотников", "kolya-plotnik": "kolya plotnik",
                 "Анна-Мария": "Анна-Мария"}
        for subject, name in cases.items():
            with self.subTest(subject), tempfile.TemporaryDirectory() as tmp:
                b, out = self.subjects(tmp, subject)
                self.assertEqual([o["name_display"] for o in b.schema2()], [name])
                self.assertEqual(out["unnamed"], 0)

    def test_a_subject_that_names_nobody_makes_no_person(self):
        cases = ("unresolved", "unresolved (candidate: kolya-plotnik?)", "—", "Speaker 2",
                 "«Speaker 2» в записи", "kolya-plotnik, petya-example", "kolya-plotnik vs petya-example",
                 "«Коля» / «Николай» — линия мебели", "«Коля» и «Петя»", "«Коля с Петей» на встрече",
                 "неназванный участник встречи", "internship candidate (unnamed)",
                 "`_sources/processed/x/2026-09-21/` — кто говорит", "cand-20260911-kolya-01",
                 "kolya-plotnik ↔ petya-example")
        for subject in cases:
            with self.subTest(subject), tempfile.TemporaryDirectory() as tmp:
                b, out = self.subjects(tmp, subject)
                self.assertEqual([o["name_display"] for o in b.schema2()], [])
                self.assertEqual((out["unnamed"], out["archived"], out["superseded"]), (1, 1, 0))
                archive = b.read(ARCHIVE)
                self.assertIn(f"**Subject:** {subject}\n", archive)  # the phrase itself is kept
                # No question replaces it, so the archive must not claim that one does.
                self.assertIn("**Resolution-action:** mechanism-removed", archive)
                self.assertNotIn("superseded-by", archive)

    def test_a_subject_that_is_a_known_candidate_is_not_a_loss(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp, body="Петя привёз плитку.\n")
            b.legacy_buffer([legacy_line()])
            b.stage("B1")
            b.write(QUEUE, "# Clarifications\n\n## Open Items\n\n## lint 2026-09-01 r (1 items — x)\n\n"
                           "### 2026-09-01 — person-identity: x\n\n**Type:** person-identity\n"
                           "**Subject:** cand-20260911-petya-01\n\n---\n")
            b.write(ARCHIVE, "# Clarifications Archive\n\n## Resolved Items\n\n")
            out = b.stage("B4")
            self.assertEqual((out["unnamed"], len(b.schema2())), (0, 1))
            self.assertIn("superseded-by person-cluster", b.read(ARCHIVE))

    def test_the_stage_reports_what_superseding_wrote(self):
        """B4 settles the mentions it rescues through B2 and B3, so its own line
        has to name those writes — otherwise the run summary shows a stage that
        only archived, while the journal holds decisions it made."""
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp, body="Петя привёз плитку, Коля сделал полку. "
                                       "Саша Прорабов закончил стяжку.\n")
            # An item whose person the registry already knows: rescuing it makes
            # B4 attach, so the counter has something to be wrong about.
            queue = self.QUEUE_TEXT.replace(
                "## Resolved Items\n\n",
                f"### 2026-09-01 — person-identity: sasha\n\n**Type:** person-identity\n"
                f"**Subject:** Саша Прорабов (прораб)\n**Source:** {NOTE}\n"
                f"**Quote:** > Саша Прорабов закончил стяжку.\n\n---\n\n## Resolved Items\n\n")
            b.write(QUEUE, queue)
            b.write(ARCHIVE, "# Clarifications Archive\n\n## Resolved Items\n\n")
            b.legacy_buffer([legacy_line()])
            b.stage("B1")
            out = b.stage("B4")
            self.assertEqual(out["archived"], 5)
            # Two of the three: «Петя» already has an occurrence from B1 (D83).
            self.assertEqual(out["superseded"], 2)
            settled = [d for d in b.journal() if d["action"] in ("attach", "propose")]
            self.assertEqual(len(settled), 1)  # the counters have a write to report
            self.assertEqual(out["attached"] + out["proposed"], len(settled))
            self.assertEqual(out["placed"], b.read(NOTE).count("<!--cand:"))


class B5Tests(unittest.TestCase):
    """The stage that clears `people:` values no registry knows.

    Its unit count and its run were both provable by a fixture that held no such
    value: the stage could do nothing at all and report itself finished."""

    def test_the_stage_counts_and_clears_a_value_the_registry_does_not_know(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.write(NOTE, note_text("Петя привёз плитку, Саша проверил.\n", pending=(),
                                    people=(OWNER, FOREMAN, "petya-NEW"))
                    .replace("created: 2026-09-11\n", f"created: 2026-09-11\nsource: {SOURCE}\n", 1))
            self.assertEqual(b.status()["stages"]["B5"], {"total": 1, "undone": 1})
            out = b.stage("B5")
            self.assertEqual((out["fixed"], out["occurrences"]), (0, 1))
            text = b.read(NOTE)
            self.assertEqual(pl.fm_items(text, "people"), [OWNER, FOREMAN])
            made = [o for o in b.schema2() if o["name_written"] == "petya-NEW"]
            self.assertEqual(len(made), 1)
            self.assertIn(made[0]["candidate_id"], pl.fm_items(text, "people_pending"))
            # The unit is a wrong value, so once cleared there are none left to count.
            self.assertEqual(b.status()["stages"]["B5"], {"total": 0, "undone": 0})

    def test_an_empty_value_names_nobody(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.write(NOTE, note_text("Саша проверил.\n", pending=(), people=(OWNER, "", "-", FOREMAN)))
            before = b.read(NOTE)
            self.assertEqual(b.status()["stages"]["B5"], {"total": 0, "undone": 0})
            out = b.stage("B5")
            self.assertEqual((out["fixed"], out["occurrences"], out["undated"]), (0, 0, []))
            self.assertEqual(b.read(NOTE), before)

    def test_a_note_without_created_takes_the_day_of_its_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.write(NOTE, note_text("Петя привёз плитку.\n", pending=(), people=(OWNER, "petya-NEW"))
                    .replace("created: 2026-09-11\n", ""))
            self.assertEqual(b.stage("B5")["occurrences"], 1)
            made = [o for o in b.schema2() if o["name_written"] == "petya-NEW"]
            self.assertEqual(made[0]["record_date"], "2026-09-11")
            self.assertEqual(b.status()["stages"]["B5"]["undone"], 0)

    def test_a_note_with_no_day_at_all_is_named_and_does_not_hold_the_conversion(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            rel = "2_areas/renovation/plan.md"
            b.write(rel, note_text("Петя привёз плитку.\n", pending=(), people=(OWNER, "petya-NEW"))
                    .replace("created: 2026-09-11\n", ""))
            before = b.read(rel)
            self.assertEqual(b.stage("B5")["undated"], [rel])
            self.assertEqual(b.status()["stages"]["B5"]["undone"], 0)
            self.assertEqual(b.read(rel), before)


class B6Tests(unittest.TestCase):
    REGISTRY = (
        "# People Registry\n\n## Owner\n\n| ID | Name | Role | Profile |\n|---|---|---|---|\n"
        f"| {OWNER} | Ivan Owner | owner | [[{OWNER}]] |\n\n"
        "## People\n\n| ID | Name | Role | Org | Profile | Tier | Mentions | Last |\n|---|---|---|---|---|---|---|---|\n"
        f"| {FOREMAN} | Саша Прорабов | foreman | renovation-example | [[{FOREMAN}]] | 2 | 9 | 2020-01-01 |\n"
        f"| {FRONTEND} | Саша Фронтендов | frontend | example-org | [[{FRONTEND}]] | 1 | 1 | 2026-09-01 |\n\n"
        "## Removed\n\n| Old ID | Kind | Successor | Date | Reason |\n|---|---|---|---|---|\n\n"
        "## ID Generation Rules\n\n1. Format: `firstname-lastname`.\n\n"
        "## Profile Template\n\n```markdown\n## People\n| ID | Name |\n```\n\n"
        "## Stale People\n\n| ID | Name | Role | Org | Profile | Tier | Mentions | Last | Reason |\n"
        "|---|---|---|---|---|---|---|---|---|\n"
    )

    def test_registry_loses_tier_and_gains_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.write(REG, self.REGISTRY)
            b.set_journal([])
            b.stage("B6")
            registry = b.read(REG)
            self.assertNotIn("Tier", registry)
            self.assertNotIn("## ID Generation Rules", registry)
            self.assertNotIn("## Profile Template", registry)
            self.assertIn("| ID | Name | Role | Org | Profile | Mentions | Last |\n", registry)
            self.assertIn("| ID | Name | Role | Org | Profile | Mentions | Last | Reason |\n", registry)
            creates = sorted((d["target"], d["basis"], d["by"], d["candidate_id"], d["edits"])
                             for d in b.journal() if d["action"] == "create")
            self.assertEqual(creates, [(FOREMAN, "legacy", "backfill", None, []),
                                       (FRONTEND, "legacy", "backfill", None, [])])
            self.assertNotIn("mentions-stale", b.check())
            self.assertEqual(b.status()["stages"]["B6"]["undone"], 0)

    def _without_profile(self, tmp, cell="-"):
        b = BackfillBase(tmp)
        b.write(REG, self.REGISTRY.replace(f"[[{FOREMAN}]]", cell))
        b.set_journal([])
        old = b.read(f"3_resources/people/{FOREMAN}.md")
        (b.root / f"3_resources/people/{FOREMAN}.md").unlink()
        return b, old

    def test_a_person_without_a_profile_gets_one_from_the_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, _ = self._without_profile(tmp)
            kept = b.read(f"3_resources/people/{FRONTEND}.md")
            out = b.stage("B6")
            self.assertEqual((out["profiles_created"], out["profiles_restored"]), ([FOREMAN], []))
            text = b.read(f"3_resources/people/{FOREMAN}.md")
            self.assertEqual(pl.fm_scalar(text, "id"), FOREMAN)
            self.assertIn("foreman @ renovation-example", text)
            self.assertIn(f"| [[{FOREMAN}]] |", b.read(REG))
            self.assertEqual(b.read(f"3_resources/people/{FRONTEND}.md"), kept)
            self.assertNotIn("profile-missing", b.check())

    def test_an_archived_profile_of_a_live_person_comes_back_whole(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, old = self._without_profile(tmp, f"[[{FOREMAN}]] (archived)")
            b.write(f"4_archive/people/{FOREMAN}.md", old)
            out = b.stage("B6")
            self.assertEqual((out["profiles_created"], out["profiles_restored"]), ([], [FOREMAN]))
            self.assertEqual(b.read(f"3_resources/people/{FOREMAN}.md"), old)
            self.assertFalse((b.root / f"4_archive/people/{FOREMAN}.md").exists())
            self.assertNotIn("(archived)", b.read(REG))

    def test_two_archived_profiles_are_left_for_the_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, old = self._without_profile(tmp)
            b.write(f"4_archive/people/{FOREMAN}.md", old)
            b.write(f"4_archive/old/{FOREMAN}.md", old)
            b.stage("B6")
            self.assertFalse((b.root / f"3_resources/people/{FOREMAN}.md").exists())
            self.assertIn("profile-missing", b.check())

    def test_an_archived_note_that_only_shares_the_name_is_not_a_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, _ = self._without_profile(tmp)
            note = "---\nid: another-note\n---\n\nx\n"
            b.write(f"4_archive/{FOREMAN}.md", note)
            self.assertEqual(b.stage("B6")["profiles_created"], [FOREMAN])
            self.assertEqual(b.read(f"4_archive/{FOREMAN}.md"), note)

    def test_without_the_template_the_conversion_still_finishes(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, _ = self._without_profile(tmp)
            (b.root / "5_meta/templates/person-template.md").unlink()
            self.assertEqual(b.stage("B6")["profiles_created"], [])
            self.assertEqual(b.status()["stages"]["B6"]["undone"], 0)
            self.assertIn("profile-missing", b.check())

    def test_mention_drift_after_the_backfill_is_not_backfill_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.write(REG, self.REGISTRY)
            b.set_journal([])
            b.stage("B6")
            b.write(REG, b.read(REG).replace(f"[[{FOREMAN}]] | 2 |", f"[[{FOREMAN}]] | 7 |"))
            self.assertIn("mentions-stale", b.check())
            self.assertEqual(b.status()["stages"]["B6"]["undone"], 0)


class AllStagesTests(unittest.TestCase):
    def test_second_run_of_all_stages_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.legacy_buffer([legacy_line(), legacy_line(name="Саша", cid="cand-20260911-sasha-01",
                                                        quote="Саша проверил.")])
            b.write(NOTE, pl.fm_add(b.read(NOTE), "people", "kolya-NEW"))
            out = b.stage("all")
            self.assertEqual([s["stage"] for s in out["stages"]], ["B1", "B2", "B3", "B5", "B4", "B6"])
            self.assertTrue(b.status()["done"], b.status())
            before = b.snapshot()
            b.stage("all")
            self.assertEqual(b.snapshot(), before)



def spaced(obj: dict) -> str:
    """The same object as another writer serialised it: default separators."""
    return json.dumps(obj, ensure_ascii=False)


class B1LogicalOccurrenceTests(unittest.TestCase):
    """§16.2 B1: one logical occurrence — rows with the same (note_id, name, quote) — is one schema-2 line."""

    def test_one_line_in_the_buffer_and_two_archives_moves_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            row = legacy_line()
            b.legacy_buffer([row])
            first_archive = spaced(row)
            b.write(f"{WEEKLY}/2026-W36-people-candidates-archived.jsonl", first_archive + "\n")
            b.write(f"{WEEKLY}/2026-W37-people-candidates-archived.jsonl",
                    spaced(dict(row, promotion_rule="bare-name")) + "\n")
            self.assertEqual(b.stage("B1")["moved"], 1)
            [occ] = b.schema2()
            self.assertEqual(occ["candidate_id"], "cand-20260911-petya-01")
            self.assertEqual(occ["legacy_sha1"], hashlib.sha1(first_archive.encode("utf-8")).hexdigest())
            self.assertEqual(b.status()["stages"]["B1"], {"total": 1, "undone": 0})
            before = b.snapshot()
            b.stage("B1")
            self.assertEqual(b.snapshot(), before)

    def test_a_group_not_wholly_dismissed_gets_no_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            row = legacy_line(name="Вася", cid="cand-20260911-vasya-01", quote="Вася звонил.")
            b.weekly("2026-W31-people-candidates-archived.jsonl", [row])
            b.weekly("2026-W32-people-candidates-dismissed.jsonl",
                     [dict(row, dismissal_reason="duplicate of an earlier mention")])
            b.stage("B1")
            self.assertEqual(len(b.schema2()), 1)
            self.assertEqual([d for d in b.journal() if d["candidate_id"]], [])

    def test_a_wholly_dismissed_group_is_dismissed_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            row = legacy_line(name="Вася", cid="cand-20260911-vasya-01", quote="Вася звонил.",
                              dismissal_reason="duplicate of an earlier mention")
            b.weekly("2026-W31-people-candidates-dismissed.jsonl", [row])
            b.write(f"{WEEKLY}/2026-W32-people-candidates-dismissed.jsonl", spaced(row) + "\n")
            b.stage("B1")
            self.assertEqual(len(b.schema2()), 1)
            self.assertEqual([(d["candidate_id"], d["action"]) for d in b.journal() if d["candidate_id"]],
                             [("cand-20260911-vasya-01", "dismiss")])

    def test_a_number_taken_by_another_logical_occurrence_gets_a_new_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            first = legacy_line()
            other = legacy_line(quote="Петя уехал за клеем.")
            b.weekly("2026-W36-people-candidates-archived.jsonl", [first])
            b.legacy_buffer([first, other])
            b.stage("B1")
            cids = sorted(o["candidate_id"] for o in b.schema2())
            self.assertEqual(len(cids), 2)
            self.assertIn("cand-20260911-petya-01", cids)
            self.assertRegex([c for c in cids if c != "cand-20260911-petya-01"][0], pl.NEW_RE.pattern)


class B2SurnameTests(unittest.TestCase):
    """§16.2 B2: a candidate with a surname attaches to the one person of the record with the
    same first key only when the surname stems are close and nobody in the registry is closer."""

    CID = "cand-20260911-sasha-01"

    def _decisions(self, name, registry_extra=None):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            if registry_extra:
                b.write(REG, b.read(REG).replace(f"| {FRONTEND} |", f"{registry_extra}\n| {FRONTEND} |", 1))
            b.legacy_buffer([legacy_line(name=name, cid=self.CID, quote=f"{name} проверил.")])
            b.stage("B1")
            b.stage("B2")
            return [(d["action"], d["target"]) for d in b.journal() if d["candidate_id"] == self.CID], b.status()

    def test_a_different_surname_stays_open(self):
        decisions, status = self._decisions("Саша Строев")
        self.assertEqual(decisions, [])
        self.assertEqual(status["stages"]["B2"]["undone"], 0)

    def test_a_close_surname_attaches(self):
        decisions, _ = self._decisions("Саша Прорабкин")
        self.assertEqual(decisions, [("attach", FOREMAN)])

    def test_a_latin_surname_is_compared_after_norm(self):
        decisions, _ = self._decisions("Саша Prorabkin")
        self.assertEqual(decisions, [("attach", FOREMAN)])

    def test_a_person_as_close_elsewhere_in_the_registry_keeps_it_open(self):
        other = "| sasha-prorabkin-example | Саша Прорабкин | tiler |  | [[sasha-prorabkin-example]] | 0 |  |"
        decisions, _ = self._decisions("Саша Прорабцев", registry_extra=other)
        self.assertEqual(decisions, [])

    def test_a_bare_name_is_proposed_not_attached(self):
        decisions, _ = self._decisions("Саша")
        self.assertEqual(decisions, [("propose", FOREMAN)])


class OwnerInHistoryTests(unittest.TestCase):
    """The owner is in nearly every record. A question «who is this?» about the
    owner is one nobody needs, and the answer has no person to attach to."""

    def test_the_owner_heard_by_full_name_is_not_a_question(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.legacy_buffer([
                legacy_line("Ivan Owner", "cand-20260911-ivan-owner-01", "Ivan Owner открыл встречу."),
                legacy_line("Ivan Other", "cand-20260911-ivan-other-01", "Ivan Other спорил."),
                legacy_line("Ivan", "cand-20260911-ivan-01", "Ivan согласился.")])
            b.stage("B1")
            self.assertEqual(b.status()["stages"]["B2"]["undone"], 1)
            b.stage("B2")
            self.assertEqual([(d["candidate_id"], d["action"], d["reason"]) for d in b.journal() if d["candidate_id"]],
                             [("cand-20260911-ivan-owner-01", "dismiss", "one_off")])
            self.assertEqual(b.status()["stages"]["B2"]["undone"], 0)


    def test_a_marker_already_placed_leaves_with_the_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.legacy_buffer([legacy_line("Ivan Owner", "cand-20260911-ivan-owner-01", "Ivan Owner открыл встречу.")])
            owner_row = f"| {OWNER} | Ivan Owner | owner | [[{OWNER}]] |"
            self.assertIn(owner_row, b.read(REG))
            b.write(NOTE, b.read(NOTE) + "\nIvan Owner открыл встречу.\n")
            whole = b.read(REG)
            b.write(REG, whole.replace(owner_row + "\n", ""))  # the owner's row was not there yet
            b.stage("B1")
            b.stage("B2")
            b.stage("B3")
            self.assertIn("cand:cand-20260911-ivan-owner-01", b.read(NOTE))
            b.write(REG, b.read(REG).replace("|---|---|---|---|\n", f"|---|---|---|---|\n{owner_row}\n", 1))
            b.stage("B2")
            self.assertNotIn("cand:cand-20260911-ivan-owner-01", b.read(NOTE))
            self.assertNotIn("state-form-mismatch", b.check())


class BackfillItemTests(unittest.TestCase):
    """The «history is not converted» item belongs to the core.

    A user may never run the conversion: the base has to live calmly for as
    long as they like, and the nightly run must not add one more identical
    question every night."""

    QUEUE = "_system/state/CLARIFICATIONS.md"
    ARCHIVE = "_system/state/CLARIFICATIONS_ARCHIVE.md"

    def base(self, tmp):
        b = BackfillBase(tmp, body="Саша обещал закончить стяжку.\n")
        b.write(self.QUEUE, "# Clarifications\n\n## Open Items\n\n")
        b.write(self.ARCHIVE, "# Clarifications Archive\n\n## Resolved Items\n\n")
        b.legacy_buffer([legacy_line()])
        return b

    def item_count(self, b) -> int:
        return b.read(self.QUEUE).count("**Type:** people-backfill-pending")

    def test_the_item_is_written_once_and_refreshed_after(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp)
            first = b.core_backfill("queue-item", "--lock", "lint")
            self.assertEqual(first["written"], True)
            self.assertEqual(self.item_count(b), 1)
            # «Refreshed» has to be distinguishable from «left as it was»: the
            # numbers move between the two runs, and the item carries the new ones.
            b.legacy_buffer([legacy_line(),
                             legacy_line(name="Зоя", cid="cand-20260905-zoya-01",
                                         note_id="20260905-meeting-three",
                                         quote="Зоя привезла краску.")])
            again = b.core_backfill("queue-item", "--lock", "lint")
            self.assertEqual((again["written"], self.item_count(b)), (True, 1))
            self.assertIn("перенести упоминания в новый вид — 2 из 2", b.read(self.QUEUE))
            self.assertNotIn("1 из 1", b.read(self.QUEUE))

    def test_thirty_nights_leave_one_item(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp)
            for _ in range(30):
                b.core_backfill("queue-item", "--lock", "lint")
            self.assertEqual(self.item_count(b), 1)

    def test_a_finished_conversion_archives_the_item(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp)
            b.core_backfill("queue-item", "--lock", "lint")
            b.stage("B1")
            b.stage("B3")
            out = b.core_backfill("queue-item", "--lock", "lint")
            self.assertEqual((out["written"], out["archived"]), (False, True))
            self.assertEqual(self.item_count(b), 0)
            archive = b.read(self.ARCHIVE)
            # The Archive Contract: an archived item says it was applied, by what
            # and why. An entry that only bears its own type records nothing.
            self.assertIn("**Type:** people-backfill-pending", archive)
            self.assertIn("**Applied:** yes", archive)
            self.assertIn("**Resolution-action:** backfill-done", archive)
            self.assertRegex(archive, r"\*\*Rationale:\*\* \S")

    def test_nothing_to_do_when_done_and_no_item(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp)
            b.stage("B1")
            b.stage("B3")
            out = b.core_backfill("queue-item", "--lock", "lint")
            self.assertEqual((out["written"], out["archived"]), (False, False))
            self.assertEqual(self.item_count(b), 0)


class EstimateTests(unittest.TestCase):
    """What a user runs before updating: counts only, no names, no quotes.

    They must be able to forward the output to the engine's author without
    forwarding their own base."""

    def test_recurring_is_counted_in_the_unit_the_queue_asks_in(self):
        """The user picks a policy by these two numbers, so they have to be
        the numbers the queue will produce: it asks per name, and «Саша Иванов»
        and «Саша» are one name — while the recorded spellings stay two, so the
        `all` number is unchanged."""
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.legacy_buffer([
                legacy_line(name="Саша Иванов", cid="cand-20260911-sasha-01",
                            note_id="20260911-meeting-one", quote="Саша Иванов привёз плитку."),
                legacy_line(name="Саша", cid="cand-20260912-sasha-02",
                            note_id="20260912-meeting-two", quote="Саша отдал ключи."),
            ])
            out = b.core_backfill("estimate", "--json")
            self.assertEqual((out["questions_all"], out["questions_recurring"]), (2, 1))

    def test_the_forecast_carries_the_numbers_it_forecasts(self):
        """The two words «all» and «recurring» are in the sentence whatever the
        counts are; what the user decides on is the figures beside them."""
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.legacy_buffer([legacy_line(), legacy_line(name="Саша", cid="cand-20260911-sasha-99",
                                                       note_id="20260912-meeting-two",
                                                       quote="Саша проверил стяжку.")])
            out = b.core_backfill("estimate", "--json")
            self.assertIn(str(out["questions_all"]), out["forecast"])
            self.assertIn(str(out["questions_recurring"]), out["forecast"])

    def test_what_the_owner_has_already_resolved_is_not_an_open_item(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.write("_system/state/CLARIFICATIONS.md",
                    "# Clarifications\n\n## Open Items\n\n"
                    "### 2026-09-01 — people-bare-name: Петя\n\n**Type:** people-bare-name\n"
                    "**Subject:** Петя\n\n---\n\n## Resolved Items\n\n"
                    "### 2026-08-01 — people-bare-name: Вася\n\n**Type:** people-bare-name\n"
                    "**Subject:** Вася\n**Resolution:** dismissed\n\n---\n"
                    "### 2026-08-02 — person-identity: kolya\n\n**Type:** person-identity\n"
                    "**Subject:** kolya\n**Resolution:** dismissed\n\n---\n")
            out = b.core_backfill("estimate", "--json")
            self.assertEqual((out["open_items"], out["open_people_items"]), (1, 1))

    def test_a_mention_that_only_the_weekly_archives_still_hold_is_counted(self):
        """The conversion reads the archives too, so a user told «about this
        many questions» must be told about those as well."""
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.legacy_buffer([legacy_line()])
            b.weekly("2026-W37-people-candidates-archived.jsonl",
                     [legacy_line(name="Зоя", cid="cand-20260905-zoya-01",
                                  note_id="20260905-meeting-three", quote="Зоя привезла краску.")])
            out = b.core_backfill("estimate", "--json")
            self.assertEqual((out["weekly_archived"], out["questions_all"]), (1, 2))

    def test_it_counts_what_the_base_holds(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.legacy_buffer([legacy_line(), legacy_line(name="Саша", cid="cand-20260911-sasha-99",
                                                       quote="Саша проверил стяжку.")])
            b.write("_system/state/CLARIFICATIONS.md",
                    "# Clarifications\n\n## Open Items\n\n"
                    "### 2026-09-01 — people-bare-name: Петя\n\n**Type:** people-bare-name\n"
                    "**Subject:** Петя\n\n---\n\n"
                    "### 2026-09-01 — link-broken-unresolvable: x\n\n"
                    "**Type:** link-broken-unresolvable\n**Subject:** x\n\n---\n")
            out = b.core_backfill("estimate", "--json")
            self.assertEqual(out["people_rows"], 2)          # two rows in the synthetic registry
            self.assertEqual(out["candidates"], 2)           # two legacy buffer lines
            self.assertEqual(out["open_items"], 2)
            self.assertEqual(out["open_people_items"], 1)
            self.assertIn("recurring", out["forecast"])
            self.assertIn("all", out["forecast"])

    def test_the_output_carries_no_names_and_no_quotes(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.legacy_buffer([legacy_line()])
            proc = b.backfill("estimate")
            text = proc.stdout + proc.stderr
            for secret in ("Петя", "Саша", "плитку", "cand-", FOREMAN, FRONTEND):
                self.assertNotIn(secret, text, f"утечка: {secret}")

    def test_it_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.legacy_buffer([legacy_line()])
            before = sorted((p.relative_to(b.root).as_posix(), p.read_bytes())
                            for p in b.root.rglob("*") if p.is_file())
            b.core_backfill("estimate", "--json")
            after = sorted((p.relative_to(b.root).as_posix(), p.read_bytes())
                           for p in b.root.rglob("*") if p.is_file())
            self.assertEqual(after, before)


class PendingItemWordsTests(unittest.TestCase):
    def test_the_item_says_what_is_left_without_engine_words(self):
        """The item is read by the owner, not by us: a stage code is a word only
        this repository knows, and nothing in the base explains it."""
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.legacy_buffer([legacy_line()])
            b.core_backfill("queue-item", "--lock", "lint")
            text = b.read(QUEUE)
            self.assertIn("people-backfill-pending", text)  # the machine field stays
            body = "\n".join(line for line in text.split("\n")
                              if not line.startswith(("**Type:**", "**Subject:**", "**Source:**",
                                                      "**Suggested action:**")))
            for code in ("B1", "B2", "B3", "B4", "B5", "B6"):
                self.assertNotIn(code, body)


class HistoricalAnswerTests(unittest.TestCase):
    """The user's answer to «ask about everyone?» is written once, by the core.

    A run that has nobody to ask must not answer for them, and an answer already
    given must not be overwritten by a later run."""

    CONFIG = "_system/state/insights-config.yaml"

    def test_the_answer_is_written_into_the_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            out = b.core_backfill("set-historical", "--value", "all", "--lock", "lint")
            self.assertEqual(out, {"historical": "all", "written": True})
            self.assertIn("historical: all", b.read(self.CONFIG))

    def test_the_answer_is_written_on_a_base_seeded_from_the_template(self):
        """The user's config is the shipped template, copied on their first
        resolve run. If the template already fills the key, their answer lands
        nowhere and the question is never asked again."""
        template = (Path(__file__).resolve().parents[4]
                    / "zettelkasten/_system/state/insights-config.yaml.template")
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.write(self.CONFIG, template.read_text(encoding="utf-8"))
            out = b.core_backfill("set-historical", "--value", "all", "--lock", "lint")
            self.assertEqual(out, {"historical": "all", "written": True})
            self.assertEqual(pl.load_policy(b.root)[0]["historical"], "all")

    def test_an_answer_already_given_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.write(self.CONFIG, "people:\n  create: auto\n  historical: all\n")
            out = b.core_backfill("set-historical", "--value", "recurring", "--lock", "lint")
            self.assertEqual(out, {"historical": "all", "written": False})
            self.assertIn("historical: all", b.read(self.CONFIG))

    def test_a_historical_key_of_another_section_is_not_this_answer(self):
        """The file holds other sections, and a key of the same name there
        belongs to them. Read as an answer, it would swallow the user's."""
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.write(self.CONFIG, "classes:\n  historical: never-auto\npeople:\n  create: auto\n")
            out = b.core_backfill("set-historical", "--value", "all", "--lock", "lint")
            self.assertEqual(out, {"historical": "all", "written": True})
            self.assertEqual(pl.load_policy(b.root)[0]["historical"], "all")
            self.assertIn("classes:\n  historical: never-auto", b.read(self.CONFIG))

    def test_other_sections_of_the_file_are_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.write(self.CONFIG, "classes:\n  lens_action: never-auto\n\npeople:\n  create: journal\n")
            b.core_backfill("set-historical", "--value", "recurring", "--lock", "lint")
            text = b.read(self.CONFIG)
            self.assertIn("classes:\n  lens_action: never-auto", text)
            self.assertIn("create: journal", text)
            self.assertIn("historical: recurring", text)

    def test_an_unknown_value_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            proc = b.backfill("set-historical", "--value", "sometimes", "--lock", "lint")
            self.assertNotEqual(proc.returncode, 0)


if __name__ == "__main__":
    unittest.main()
