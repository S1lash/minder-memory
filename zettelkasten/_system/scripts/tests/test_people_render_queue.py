"""`people_core.py render-queue` (SDD §5.9, §12.3): the person-cluster item,
its group, in-place rewrite and the archive. E33, E34, E48.

Every name is invented; the queue files are synthetic.
"""

from __future__ import annotations

import tempfile
import unittest

from tests._people_core_fixture import (  # type: ignore
    FOREMAN, FRONTEND, JOURNAL, NOTE, NOTE_ID, X, Y,
    PeopleBase, decision, legacy_creates, note_text, occurrence,
)
import people_lib as pl  # type: ignore

QUEUE = "_system/state/CLARIFICATIONS.md"
ARCHIVE = "_system/state/CLARIFICATIONS_ARCHIVE.md"
Z = "cand-20260801-9a8b7c6d-sasha-1"
NOTE_Z = "_records/meetings/20260801-meeting-example-earlier.md"

OLDER_GROUP = """## lint 2026-09-10 lint-20260910-001 (1 item — 1 link-broken-unresolvable)

### 2026-09-10 — link-broken-unresolvable: example

**Type:** link-broken-unresolvable
**Subject:** example-note
**Applied:** no
"""

QUEUE_TEXT = "# Clarifications\n\n## Open Items\n\n" + OLDER_GROUP

ARCHIVE_TEXT = """# Clarifications Archive

## Resolved Items

### 2026-08-01 — older-type: example

**Type:** older-type
**Subject:** old-subject
**Applied:** yes

---
"""

X_TEXTS = {
    "suggested_action": "person-attach",
    "proposal": f"person-attach → {FOREMAN}",
    "evidence": ["Речь о стяжке."],
    "competitors": [f"{FRONTEND} — тоже Саша, но фронтенд, ремонт не упоминается"],
    "context": "Скорее всего это прораб.",
}


def item_x(date="2026-09-15", fragments=1, last="2026-09-11", mentions=None, prior="none",
           candidates=X) -> str:
    mentions = mentions or [f"- [[{NOTE_ID}]] (2026-09-11) — «Саша обещал закончить стяжку.»"]
    plural = "fragment" if fragments == 1 else "fragments"
    return (f"### {date} — person-cluster: «Саша» — {fragments} {plural}, 2026-09-11 → {last}\n\n"
            f"**Type:** person-cluster\n**Subject:** {X}\n**Source:** people-resolutions.jsonl\n"
            f"**Candidates:** {candidates}\n**Suggested action:** person-attach\n"
            f"**Confidence tier:** surfaced\n**Applied:** no\n"
            f"**Proposal:** person-attach → {FOREMAN}\n**Prior answer:** {prior}\n\n"
            f"**Evidence:**\n- Речь о стяжке.\n\n"
            f"**Competitors:**\n- {FRONTEND} — тоже Саша, но фронтенд, ремонт не упоминается\n\n"
            f"**Mentions:**\n" + "\n".join(mentions) + "\n\n"
            f"**Context:** Скорее всего это прораб.")


def queue_base(tmp) -> PeopleBase:
    b = PeopleBase(tmp)
    b.write(QUEUE, QUEUE_TEXT)
    b.write(ARCHIVE, ARCHIVE_TEXT)
    return b


def render(b, items, date="2026-09-15", run_id="lint-20260915-001"):
    texts = b.json_file("texts", {"date": date, "run_id": run_id, "items": items})
    return b.core("render-queue", "--lock", "lint", "--texts-file", texts)


class RenderTests(unittest.TestCase):
    def test_new_cluster_item_format_and_group_placement(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            code, out = render(b, {X: X_TEXTS})
            self.assertEqual((code, out), (0, {"rendered": [X], "archived": []}))
            self.assertEqual(b.read(QUEUE),
                             "# Clarifications\n\n## Open Items\n\n"
                             "## lint 2026-09-15 lint-20260915-001 (1 item — 1 person-cluster)\n\n"
                             + item_x() + "\n\n---\n\n" + OLDER_GROUP)
            self.assertEqual(b.read(ARCHIVE), ARCHIVE_TEXT)

    def test_idempotent_without_texts(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            render(b, {X: X_TEXTS})
            before = b.snapshot()
            code, out = render(b, {}, date="2026-09-16", run_id="lint-20260916-001")
            self.assertEqual((code, out), (0, {"rendered": [], "archived": []}))
            self.assertEqual(b.snapshot(), before)

    def test_second_cluster_joins_the_current_run_group(self):
        """A second name asked in the same run joins the same group. It has to be
        another name: one family holds at most one open question at a time."""
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            render(b, {X: X_TEXTS})
            b.write(NOTE, note_text(f"Саша<!--cand:{X}--> и Оля<!--cand:{Y}-->.\n", pending=(X, Y)))
            b.set_buffer([occurrence(), occurrence(Y, captured_at="2026-09-11T23:05:00Z",
                                                   name_written="Оля", name_display="Оля",
                                                   quote="Оля придёт завтра.", proposed_id=None,
                                                   proposal_evidence=None)])
            y_texts = {"suggested_action": "person-dismiss", "dismiss_reason": "one_off",
                       "proposal": "упоминание разовое", "evidence": [], "competitors": [],
                       "context": "Непонятно, кто это."}
            code, out = render(b, {Y: y_texts})
            self.assertEqual((code, out), (0, {"rendered": [Y], "archived": []}))
            text = b.read(QUEUE)
            self.assertIn("## lint 2026-09-15 lint-20260915-001 (2 items — 2 person-cluster)\n\n### 2026-09-15 — person-cluster: «Саша»", text)
            self.assertIn("person-cluster: «Оля»", text)
            self.assertLess(text.index(f"**Subject:** {X}"), text.index(f"**Subject:** {Y}"))
            self.assertIn("**Evidence:**\n- none\n\n**Competitors:**\n- none\n\n", text)
            self.assertIn("**Proposal:** упоминание разовое\n", text)

    def test_closed_cluster_is_archived_and_empty_group_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            render(b, {X: X_TEXTS})
            code, out = b.core("attach", "--lock", "resolve", "--candidate", X, "--person", FOREMAN,
                               "--basis", "owner", "--by", "resolve")
            self.assertEqual(code, 0, out)
            attach_id = out["decisions"][0]
            code, out = render(b, {}, date="2026-09-16", run_id="lint-20260916-001")
            self.assertEqual((code, out), (0, {"rendered": [], "archived": [X]}))
            self.assertEqual(b.read(QUEUE), QUEUE_TEXT)
            self.assertEqual(b.read(ARCHIVE),
                             "# Clarifications Archive\n\n## Resolved Items\n\n"
                             "### 2026-09-15 — person-cluster: «Саша» — 1 fragment, 2026-09-11 → 2026-09-11\n\n"
                             f"**Type:** person-cluster\n**Subject:** {X}\n**Applied:** yes\n"
                             f"**Resolution-action:** resolved-by {attach_id}\n**Rationale:** owner decision\n\n"
                             "---\n\n"
                             + ARCHIVE_TEXT.split("## Resolved Items\n\n", 1)[1])

    def test_render_queue_skips_already_archived(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            render(b, {X: X_TEXTS})
            b.core("attach", "--lock", "resolve", "--candidate", X, "--person", FOREMAN,
                   "--basis", "owner", "--by", "resolve")
            decision = [d for d in b.journal() if d["action"] == "attach"][-1]["decision_id"]
            archived_by_resolve = (ARCHIVE_TEXT + f"\n### resolved elsewhere\n\n**Type:** person-cluster\n"
                                   f"**Subject:** {X}\n**Applied:** yes\n"
                                   f"**Resolution-action:** resolved-by {decision}\n\n---\n")
            b.write(ARCHIVE, archived_by_resolve)
            code, out = render(b, {}, date="2026-09-16", run_id="lint-20260916-001")
            self.assertEqual((code, out), (0, {"rendered": [], "archived": []}))
            self.assertEqual(b.read(QUEUE), QUEUE_TEXT)
            self.assertEqual(b.read(ARCHIVE), archived_by_resolve)

    def test_a_second_question_on_the_same_subject_leaves_its_own_record(self):
        """A subject can be asked about twice — merged once, anchored again
        later. The archive must carry the second answer too: a block bearing
        the same Subject from an earlier round is not a record of this one."""
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            render(b, {X: X_TEXTS})
            old_round = ARCHIVE_TEXT + (f"\n### 2026-09-01 — person-cluster: «Саша»\n\n"
                                        f"**Type:** person-cluster\n**Subject:** {X}\n"
                                        f"**Applied:** yes\n**Resolution-action:** merged-into {Y}\n"
                                        f"**Rationale:** owner decision\n\n---\n")
            b.write(ARCHIVE, old_round)
            b.core("attach", "--lock", "resolve", "--candidate", X, "--person", FOREMAN,
                   "--basis", "owner", "--by", "resolve")
            code, out = render(b, {}, date="2026-09-16", run_id="lint-20260916-001")
            self.assertEqual((code, out["archived"]), (0, [X]))
            archive = b.read(ARCHIVE)
            self.assertIn(f"merged-into {Y}", archive)
            self.assertIn("resolved-by dec-", archive)

    def test_render_queue_prior_answer_for_bare_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            b.write(NOTE, note_text(f"[[{FOREMAN}|Саша]]<!--cand:{X}--> и Саша<!--cand:{Y}-->.\n", pending=(Y,),
                                    people=("ivan-owner-example", FOREMAN)))
            b.set_buffer([occurrence(), occurrence(Y, captured_at="2026-09-11T23:05:00Z",
                                                   quote="Саша придёт завтра.")])
            b.set_journal(legacy_creates() + [decision("attach", target=FOREMAN, ts="2026-09-12T01:02:03Z")])
            code, out = render(b, {Y: dict(X_TEXTS)})
            self.assertEqual(code, 0, out)
            self.assertIn(f"**Prior answer:** «2026-09-12: attach → {FOREMAN}»\n", b.read(QUEUE))

    def test_a_cluster_with_a_surname_gets_no_precedent(self):
        """A precedent is for a bare name, where the owner's last answer about
        that name is the nearest thing to evidence. A cluster the base knows by
        surname is a different person, and showing someone else's answer as its
        precedent is exactly the confusion the name family warns about."""
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            b.write(NOTE, note_text(f"[[{FOREMAN}|Саша]]<!--cand:{X}--> и Саша Иванов<!--cand:{Y}-->.\n",
                                    pending=(Y,), people=("ivan-owner-example", FOREMAN)))
            b.set_buffer([occurrence(), occurrence(Y, captured_at="2026-09-11T23:05:00Z",
                                                   name_display="Саша Иванов", surname_display="Иванов",
                                                   quote="Саша Иванов придёт завтра.")])
            b.set_journal(legacy_creates() + [decision("attach", target=FOREMAN, ts="2026-09-12T01:02:03Z")])
            self.assertEqual(render(b, {Y: dict(X_TEXTS)})[0], 0)
            self.assertIn("**Prior answer:** none\n", b.read(QUEUE))

    def test_a_precedent_about_a_dismissal_says_it_in_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            b.write(NOTE, note_text(f"Саша<!--cand:{X}--> и Саша<!--cand:{Y}-->.\n", pending=(X, Y),
                                    people=("ivan-owner-example",)))
            b.set_buffer([occurrence(), occurrence(Y, captured_at="2026-09-11T23:05:00Z",
                                                   quote="Саша придёт завтра.")])
            b.set_journal(legacy_creates() + [decision("dismiss", target=None, ts="2026-09-12T01:02:03Z",
                                                       reason="not_person")])
            self.assertEqual(render(b, {Y: dict(X_TEXTS)})[0], 0)
            line = [l for l in b.read(QUEUE).split("\n") if l.startswith("**Prior answer:**")][0]
            # The words themselves, not merely the absence of ours: a precedent
            # that reads «разовое упоминание» where the owner said «это не
            # человек» tells them the opposite of what they decided.
            self.assertEqual(line, "**Prior answer:** «2026-09-12: отклонил — это не человек»")

    def test_the_words_of_a_precedent_match_the_reason_given(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            b.write(NOTE, note_text(f"Саша<!--cand:{X}--> и Саша<!--cand:{Y}-->.\n", pending=(X, Y),
                                    people=("ivan-owner-example",)))
            b.set_buffer([occurrence(), occurrence(Y, captured_at="2026-09-11T23:05:00Z",
                                                   quote="Саша придёт завтра.")])
            b.set_journal(legacy_creates() + [decision("dismiss", target=None, ts="2026-09-12T01:02:03Z",
                                                       reason="one_off")])
            self.assertEqual(render(b, {Y: dict(X_TEXTS)})[0], 0)
            line = [l for l in b.read(QUEUE).split("\n") if l.startswith("**Prior answer:**")][0]
            self.assertEqual(line, "**Prior answer:** «2026-09-12: отклонил — разовое упоминание»")

    def test_render_queue_archives_merged_anchor(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            render(b, {X: X_TEXTS})
            b.write(NOTE_Z, "---\nid: 20260801-meeting-example-earlier\ntitle: Раньше\nlayer: record\n"
                            f"created: 2026-08-01\npeople: []\npeople_pending:\n  - {Z}\n---\n\n"
                            f"Саша<!--cand:{Z}--> звонил.\n")
            b.set_buffer(b.buffer() + [occurrence(Z, files=[NOTE_Z], record_id="20260801-meeting-example-earlier",
                                                  record_date="2026-08-01", quote="Саша звонил.",
                                                  captured_at="2026-08-01T10:00:00Z")])
            link = decision("link", cid=X, target=Z, basis="context", by="lint", policy="auto",
                            role_conflict=False, evidence="та же стяжка", ts="2026-09-15T10:00:00Z")
            pl.append_jsonl(b.root / JOURNAL, link)
            code, out = render(b, {Z: X_TEXTS}, date="2026-09-16", run_id="lint-20260916-001")
            self.assertEqual((code, out), (0, {"rendered": [Z], "archived": [X]}))
            archive = b.read(ARCHIVE)
            self.assertIn(f"**Subject:** {X}\n**Applied:** yes\n**Resolution-action:** merged-into {Z}\n"
                          "**Rationale:** auto: basis context by lint\n", archive)
            queue = b.read(QUEUE)
            self.assertIn("## lint 2026-09-16 lint-20260916-001 (1 item — 1 person-cluster)", queue)
            self.assertIn(f"**Subject:** {Z}\n", queue)
            self.assertIn(f"**Candidates:** {Z}, {X}\n", queue)
            self.assertIn("— 2 fragments, 2026-08-01 → 2026-09-11\n", queue)
            self.assertNotIn(f"**Subject:** {X}\n", queue)
            self.assertNotIn("lint-20260915-001", queue)


class ItemBoundaryTests(unittest.TestCase):
    """§5.9 «Границы пункта»: only a person-cluster item's own lines and its
    group's header change; intro paragraphs and foreign items stay byte for byte."""

    HEAD = "# Clarifications Needed\n\n---\n\n## Open Items\n\n"
    INTRO = "\nIntro paragraph written by a producer.\n\n"
    FOREIGN = ("### 2026-09-13 — frontmatter-unfixable-schema: five notes\n\n"
               "**Type:** frontmatter-unfixable-schema\n**Subject:** five notes\n\n"
               "### Details\n\n| a | b |\n|---|---|\n\n---\n\n")
    CLUSTER = ("### 2026-09-12 — person-cluster: «Саша» — 1 fragment, 2026-09-11 → 2026-09-11\n\n"
               f"**Type:** person-cluster\n**Subject:** {X}\n**Applied:** no\n\n---\n\n")
    NEXT = ("## process 2026-09-11 batch 20260911-230438 (1 item — 1 source-format-anomaly)\n\n"
            "### 2026-09-11 — source-format-anomaly: x\n\n**Type:** source-format-anomaly\n")

    def test_archiving_changes_only_the_item_and_the_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            b.write(QUEUE, self.HEAD
                    + "## lint 2026-09-13 lint-20260913-001 (2 items — 1 frontmatter-unfixable-schema, 1 person-cluster)\n"
                    + self.INTRO + self.FOREIGN + self.CLUSTER + self.NEXT)
            code, out = b.core("dismiss", "--lock", "resolve", "--candidate", X, "--reason", "one_off",
                               "--by", "resolve")
            self.assertEqual(code, 0, out)
            dismiss_id = out["decisions"][0]
            code, out = render(b, {})
            self.assertEqual((code, out), (0, {"rendered": [], "archived": [X]}))
            self.assertEqual(b.read(QUEUE), self.HEAD
                             + "## lint 2026-09-13 lint-20260913-001 (1 item — 1 frontmatter-unfixable-schema)\n"
                             + self.INTRO + self.FOREIGN + self.NEXT)
            self.assertIn(f"**Subject:** {X}\n**Applied:** yes\n**Resolution-action:** resolved-by {dismiss_id}\n",
                          b.read(ARCHIVE))

    def test_rewrite_keeps_the_rest_of_the_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            foreign = ("### 2026-09-15 — link-broken-unresolvable: example\n\n**Type:** link-broken-unresolvable\n"
                       "**Subject:** example-note\n\n### Sub\n\ntext\n\n---\n\n")
            header = "## lint 2026-09-15 lint-20260915-001 (2 items — 1 person-cluster, 1 link-broken-unresolvable)\n"
            b.write(QUEUE, "# Clarifications\n\n## Open Items\n\n" + header + "\nIntro.\n\n"
                    + item_x() + "\n\n---\n\n" + foreign + OLDER_GROUP)
            RewriteTests()._second_mention(b)
            code, out = render(b, {X: X_TEXTS}, date="2026-09-16", run_id="lint-20260916-001")
            self.assertEqual((code, out), (0, {"rendered": [X], "archived": []}))
            rewritten = item_x(date="2026-09-16", fragments=2, last="2026-09-12", mentions=[
                f"- [[{NOTE_ID}]] (2026-09-11) — «Саша обещал закончить стяжку.»",
                "- [[20260912-meeting-example-followup]] (2026-09-12) — «Саша пришёл.»",
            ])
            self.assertEqual(b.read(QUEUE), "# Clarifications\n\n## Open Items\n\n" + header + "\nIntro.\n\n"
                             + rewritten + "\n\n---\n\n" + foreign + OLDER_GROUP)

    def test_item_without_a_known_resolution_stays(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            unknown = "cand-20260701-0a0b0c0d-sasha-1"
            queue = ("# Clarifications\n\n## Open Items\n\n"
                     "## lint 2026-09-14 lint-20260914-001 (1 item — 1 person-cluster)\n\n"
                     "### 2026-09-14 — person-cluster: «Саша» — 1 fragment, 2026-07-01 → 2026-07-01\n\n"
                     f"**Type:** person-cluster\n**Subject:** {unknown}\n**Applied:** no\n\n---\n\n" + OLDER_GROUP)
            b.write(QUEUE, queue)
            code, out = render(b, {X: X_TEXTS})
            self.assertEqual((code, out["archived"]), (0, []))
            self.assertIn(f"**Subject:** {unknown}\n", b.read(QUEUE))
            self.assertNotIn(unknown, b.read(ARCHIVE))


class UntouchedGroupTests(unittest.TestCase):
    """D55: groups the core does not change leave the file byte for byte —
    including the older group shape with no counter and no `---` separators."""

    OLD_GROUPS = ("## process 2026-06-01 20260601-120000\n\n"
                  "### 2026-06-01 — older-shape: first\n\n**Type:** older-shape\n**Subject:** a\n\n"
                  "### 2026-06-01 — older-shape: second\n\n**Type:** older-shape\n**Subject:** b\n"
                  "\n## maintain 2026-05-01 20260501-090000\n\n"
                  "### 2026-05-01 — older-shape: third\n\n**Type:** older-shape\n**Subject:** c\n")

    def test_untouched_older_groups_stay_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            b.write(QUEUE, "# Clarifications\n\n## Open Items\n\n" + OLDER_GROUP + "\n---\n\n" + self.OLD_GROUPS)
            code, out = render(b, {X: X_TEXTS})
            self.assertEqual((code, out), (0, {"rendered": [X], "archived": []}))
            self.assertTrue(b.read(QUEUE).endswith("\n---\n\n" + OLDER_GROUP + "\n---\n\n" + self.OLD_GROUPS))


class RewriteTests(unittest.TestCase):
    def _second_mention(self, b):
        note2 = "_records/meetings/20260912-meeting-example-followup.md"
        b.write(note2, "---\nid: 20260912-meeting-example-followup\ntitle: Продолжение\nlayer: record\n"
                       f"created: 2026-09-12\npeople: []\npeople_pending:\n  - {X}\n---\n\nСаша<!--cand:{X}--> пришёл.\n")
        b.set_buffer(b.buffer() + [occurrence(files=[note2], record_id="20260912-meeting-example-followup",
                                              record_date="2026-09-12", quote="Саша пришёл.",
                                              captured_at="2026-09-12T20:00:00Z")])

    def test_changed_mentions_rewrite_the_item_in_place(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            render(b, {X: X_TEXTS})
            self._second_mention(b)
            code, out = render(b, {X: X_TEXTS}, date="2026-09-16", run_id="lint-20260916-001")
            self.assertEqual((code, out), (0, {"rendered": [X], "archived": []}))
            expected_item = item_x(date="2026-09-16", fragments=2, last="2026-09-12", mentions=[
                f"- [[{NOTE_ID}]] (2026-09-11) — «Саша обещал закончить стяжку.»",
                "- [[20260912-meeting-example-followup]] (2026-09-12) — «Саша пришёл.»",
            ])
            self.assertEqual(b.read(QUEUE),
                             "# Clarifications\n\n## Open Items\n\n"
                             "## lint 2026-09-15 lint-20260915-001 (1 item — 1 person-cluster)\n\n"
                             + expected_item + "\n\n---\n\n" + OLDER_GROUP)

    def test_rewrite_without_texts_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            render(b, {X: X_TEXTS})
            self._second_mention(b)
            before = b.snapshot()
            code, out = render(b, {}, date="2026-09-16", run_id="lint-20260916-001")
            self.assertEqual((code, out["error"]), (6, "E_TEXTS_MISSING"))
            self.assertEqual(out["anchors"], [X])
            self.assertEqual(b.snapshot(), before)


class RefusalTests(unittest.TestCase):
    def test_new_cluster_without_texts_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            before = b.snapshot()
            code, out = render(b, {})
            self.assertEqual((code, out["error"], out["anchors"]), (6, "E_TEXTS_MISSING", [X]))
            self.assertEqual(b.snapshot(), before)

    def test_invalid_suggested_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            code, out = render(b, {X: dict(X_TEXTS, suggested_action="person-guess")})
            self.assertEqual((code, out["error"]), (6, "E_SCHEMA"))

    def test_only_lint_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            texts = b.json_file("texts", {"date": "2026-09-15", "run_id": "lint-20260915-001", "items": {}})
            proc = b.run("render-queue", "--lock", "resolve", "--texts-file", texts)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("invalid choice", proc.stderr)
            self.assertIn("--lock", proc.stderr)


class FragmentCountTests(unittest.TestCase):
    """The header counts in words the owner reads: one fragment, two fragments."""

    def test_one_fragment_is_singular_and_two_are_plural(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            render(b, {X: X_TEXTS})
            self.assertIn("— 1 fragment, ", b.read(QUEUE))
            b.set_buffer([occurrence(), occurrence(Y, files=(NOTE,), record_id=NOTE_ID)])
            b.core("link", "--lock", "lint", "--candidate", X, "--target", Y,
                   "--by", "lint", "--role-conflict", "false")
            render(b, {X: X_TEXTS}, date="2026-09-16", run_id="lint-20260916-001")
            self.assertIn("— 2 fragments, ", b.read(QUEUE))


DISMISS_TEXTS = dict(X_TEXTS, suggested_action="person-dismiss", dismiss_reason="one_off",
                     proposal="упоминание разовое, дальше о нём речи нет", competitors=[])
NOT_PERSON_TEXTS = dict(X_TEXTS, suggested_action="person-dismiss", dismiss_reason="not_person",
                        proposal="это не человек, а артефакт расшифровки", competitors=[])


def quoted(text: str, cid=X, **over):
    """An occurrence of «Саша» whose quote is `text`."""
    return occurrence(cid, files=(NOTE,), quote=text, **over)


class MentionFragmentTests(unittest.TestCase):
    """The fragment shown is the one that lets the owner check the name."""

    def test_the_sentence_with_the_name_is_shown_not_the_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            b.set_buffer([quoted("Стяжку обещали к пятнице. Саша привезёт смесь в среду.")])
            render(b, {X: X_TEXTS})
            self.assertIn("— «Саша привезёт смесь в среду.»", b.read(QUEUE))

    def test_the_first_name_alone_counts_as_the_name(self):
        """«Саша Прорабов» spoken as «Саша» is still checkable by the owner:
        the mark means the fragment names nobody, not that it is not in full."""
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            b.set_buffer([quoted("Смесь привезут в среду. Саше передали ключи.",
                                 name_display="Саша Прорабов", surname_display="Прорабов")])
            render(b, {X: X_TEXTS})
            queue = b.read(QUEUE)
            self.assertIn("— «Саше передали ключи.»", queue)
            self.assertNotIn("имени во фрагменте нет", queue)

    def test_a_quote_without_the_name_is_marked_and_shown_whole(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            whole = "Стяжку обещали к пятнице. Смесь привезут в среду."
            b.set_buffer([quoted(whole)])
            render(b, {X: X_TEXTS})
            self.assertIn(f"— имени во фрагменте нет — «{whole}»", b.read(QUEUE))


class UnverifiableDismissTests(unittest.TestCase):
    """A fragment that cannot be checked is a fact about our record, not about
    the person: it never becomes a proposal to erase them."""

    def test_a_one_off_dismissal_is_refused_when_no_quote_carries_the_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            b.set_buffer([quoted("Смесь привезут в среду, стяжку закончат к пятнице.")])
            before = b.read(QUEUE)
            code, out = render(b, {X: DISMISS_TEXTS})
            self.assertEqual((code, out["error"]), (6, "E_DISMISS_UNVERIFIABLE"))
            self.assertEqual(b.read(QUEUE), before)

    def test_a_first_name_alone_does_not_make_a_surnamed_cluster_checkable(self):
        """Two different questions, and they must not share an answer: the shown
        fragment asks «is the name spoken here», and «Саша» is; the gate asks
        «can the owner check THIS person», and a first name shared by dozens
        cannot answer that for a cluster the base knows by surname."""
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            b.set_buffer([quoted("Саша обещал закончить стяжку.", name_display="Саша Прорабов",
                                 surname_display="Прорабов")])
            code, out = render(b, {X: DISMISS_TEXTS})
            self.assertEqual((code, out["error"]), (6, "E_DISMISS_UNVERIFIABLE"))

    def test_the_shown_fragment_still_takes_the_first_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            b.set_buffer([quoted("Смесь привезут в среду. Саша обещал закончить стяжку.",
                                 name_display="Саша Прорабов", surname_display="Прорабов")])
            self.assertEqual(render(b, {X: X_TEXTS})[0], 0)
            text = b.read(QUEUE)
            self.assertIn("— «Саша обещал закончить стяжку.»", text)
            self.assertNotIn("имени во фрагменте нет", text)

    def test_the_name_in_any_one_quote_is_enough(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            b.set_buffer([quoted("Смесь привезут в среду."),
                          quoted("Саша обещал закончить стяжку.", cid=Y)])
            b.core("link", "--lock", "lint", "--candidate", X, "--target", Y,
                   "--by", "lint", "--role-conflict", "false")
            code, out = render(b, {X: DISMISS_TEXTS})
            self.assertEqual((code, out["rendered"]), (0, [X]))

    def test_not_a_person_passes_without_any_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            b.set_buffer([quoted("Смесь привезут в среду, стяжку закончат к пятнице.")])
            code, out = render(b, {X: NOT_PERSON_TEXTS})
            self.assertEqual((code, out["rendered"]), (0, [X]))


class DismissReasonTests(unittest.TestCase):
    """The reason is a field the core reads, never a word inside the sentence
    the owner reads."""

    def test_a_dismissal_without_a_reason_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            texts = {k: v for k, v in DISMISS_TEXTS.items() if k != "dismiss_reason"}
            code, out = render(b, {X: texts})
            self.assertEqual((code, out["error"]), (6, "E_SCHEMA"))

    def test_an_unknown_reason_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            code, out = render(b, {X: dict(DISMISS_TEXTS, dismiss_reason="maybe")})
            self.assertEqual((code, out["error"]), (6, "E_SCHEMA"))

    def test_the_reason_is_refused_on_any_other_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            code, out = render(b, {X: dict(X_TEXTS, dismiss_reason="one_off")})
            self.assertEqual((code, out["error"]), (6, "E_SCHEMA"))

    def test_the_proposal_text_never_decides(self):
        """A human sentence that happens to say «not_person» does not open the
        gate; only the field does."""
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            b.set_buffer([quoted("Смесь привезут в среду, стяжку закончат к пятнице.")])
            code, out = render(b, {X: dict(DISMISS_TEXTS,
                                           proposal="по-моему это not_person, а не человек")})
            self.assertEqual((code, out["error"]), (6, "E_DISMISS_UNVERIFIABLE"))


class CarriedFieldsTests(unittest.TestCase):
    """An item is rebuilt from scratch on every rewrite, and a line another
    skill wrote into it would go with the old text. `Last reviewed` is the only
    trace that the owner has already been through part of the cluster."""

    def test_a_line_another_skill_wrote_survives_the_rewrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            self.assertEqual(render(b, {X: X_TEXTS})[0], 0)
            marked = b.read(QUEUE).replace(f"**Subject:** {X}\n",
                                           f"**Subject:** {X}\n**Last reviewed:** 2026-09-15 — partially decided\n")
            b.write(QUEUE, marked)
            b.set_buffer([occurrence(), occurrence(Y, captured_at="2026-09-11T23:05:00Z",
                                                   quote="Саша придёт завтра.")])
            b.core("link", "--lock", "lint", "--candidate", X, "--target", Y,
                   "--by", "lint", "--role-conflict", "false")
            code, out = render(b, {X: X_TEXTS}, date="2026-09-16", run_id="lint-20260916-001")
            self.assertEqual((code, out["rendered"]), (0, [X]))  # the item was rebuilt
            text = b.read(QUEUE)
            self.assertIn(f"**Candidates:** {X}, {Y}", text)
            self.assertIn("**Last reviewed:** 2026-09-15 — partially decided", text)


class DismissReasonInTheItemTests(unittest.TestCase):
    """The reason is decided when the item is written and acted on when it is
    answered — by another session, which reads the queue file and nothing else.
    Left out of the item, it has to be guessed a second time."""

    def test_a_dismiss_item_carries_the_reason_it_was_gated_on(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            b.set_buffer([quoted("Саша обещал закончить стяжку.")])
            self.assertEqual(render(b, {X: DISMISS_TEXTS})[0], 0)
            self.assertIn("**Dismiss reason:** one_off\n", b.read(QUEUE))

    def test_an_item_that_is_not_a_dismissal_has_no_such_field(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            self.assertEqual(render(b, {X: X_TEXTS})[0], 0)
            self.assertNotIn("**Dismiss reason:**", b.read(QUEUE))


class QuotedFragmentTests(unittest.TestCase):
    def test_a_quote_already_in_guillemets_is_not_wrapped_twice(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            b.set_buffer([quoted("«Саша обещал закончить стяжку.»")])
            queue_line = [line for line in (render(b, {X: X_TEXTS}) or [None]) if False]
            text = b.read(QUEUE)
            self.assertIn("— «Саша обещал закончить стяжку.»", text)
            self.assertNotIn("««", text)


if __name__ == "__main__":
    unittest.main()
