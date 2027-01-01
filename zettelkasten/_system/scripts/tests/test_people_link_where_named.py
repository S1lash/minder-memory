"""A link only where the note names the person: `names_person`, the files of a
converted mention, `attach` / `create` on a note that only carries a pending entry,
and the conversion's own attach.

A note derived from a record is not about everybody the record heard. Linked all the
same, it counts as a mention of the person and lists them among its people.

Every name is invented.
"""

from __future__ import annotations

import tempfile
import unittest

from tests._people_core_fixture import (  # type: ignore
    FOREMAN, FRONTEND, JOURNAL, NOTE, NOTE_ID, OWNER, REG, X, Y,
    PeopleBase, decision, legacy_creates, note_text, occurrence,
)
from tests.test_people_backfill import BackfillBase, SOURCE, legacy_line  # type: ignore
import people_backfill as pb  # type: ignore
import people_lib as pl  # type: ignore

DERIVED = "2_areas/work/renovation-plan.md"
SECOND = "_records/meetings/20260911-meeting-example-second.md"
PROFILE = f"3_resources/people/{FOREMAN}.md"
PETYA = "cand-20260911-petya-01"

FM = "---\nid: some-note\ntitle: Заметка\ntags:\n  - note\n---\n\n"


def names(body: str, name: str, who: str | None = None, aliases=(), frontmatter: str = FM) -> bool:
    tokens = name.split()
    occ = occurrence(name_written=name, name_display=name,
                     surname_display=tokens[-1] if len(tokens) > 1 else None)
    person = pl.PersonRecord("someone-example", who, aliases=tuple(aliases)) if who else None
    return pl.names_person(frontmatter + body + "\n", occ, person)


class NamesPersonTests(unittest.TestCase):
    def each(self, expected: bool, *cases) -> None:
        for body, name, *rest in cases:
            with self.subTest(body=body, name=name):
                self.assertIs(names(body, name, *rest), expected)

    def test_any_form_of_the_first_name_in_any_case(self):
        self.each(True,
                  ("Павел привёз плитку.", "Павел"),
                  ("Смету отдали Павлу.", "Павел"),          # the vowel is dropped
                  ("Позвонить Льву завтра.", "Лев"),
                  ("Спросить у Лёши.", "Лёша"),
                  ("Отдать Лёше ключи.", "Лёша"),
                  ("Отдать Леше ключи.", "Лёша"),
                  ("Ключи отдали Алексею.", "Лёша"),         # another form of the same key, soft final
                  ("Договорились с Игорем.", "Игорь"),
                  ("Написать Пете.", "Пётр"),
                  ("Отправили Петру.", "Петя"),
                  ("Спросить СТАНИСЛАВА.", "Слава"),         # through a key `shared` lists second
                  ("Добрыне передали ключ.", "Добрыня"))     # a name in no table

    def test_a_longer_word_is_not_the_name(self):
        self.each(False,
                  ("Павильон закрыт, левый вход тоже.", "Павел"),
                  ("Левый вход закрыт.", "Лев"),
                  ("Обсудили план.", "Лёша"))

    def test_a_first_name_before_somebody_elses_surname_is_somebody_else(self):
        self.each(False,
                  ("Павел Чужаков прислал счёт.", "Павел Плиткин"),
                  ("Павлу Чужакову прислали счёт.", "Павел", "Паша Плиткин"),
                  ("Саша Фронтендов прислал счёт.", "Саша", "Саша Прорабов"))

    def test_a_first_name_before_the_persons_own_surname_or_a_plain_word_is_a_hit(self):
        self.each(True,
                  ("Павлу Плиткину прислали счёт.", "Павел Плиткин"),
                  ("Павел Плиткин прислал счёт.", "Павел", "Паша Плиткин"),
                  ("Паша Девичьев прислал счёт.", "Павел", "Павел Плиткин", ("Павел Девичьев",)),
                  ("Павел прислал счёт.", "Павел Плиткин"),
                  ("Павел Чужаков прислал счёт, а Павел его принял.", "Павел Плиткин"))

    def test_the_surname_alone_is_enough(self):
        self.each(True,
                  ("Плиткину отправили договор.", "Павел Плиткин"),
                  ("Договор у Плиткина.", "Павел", "Паша Плиткин"),
                  ("Договор у Девичьева.", "Павел", "Павел Плиткин", ("Паша Девичьев",)))

    def test_another_surname_is_not(self):
        self.each(False, ("Чужакову отправили договор.", "Павел", "Павел Плиткин", ("Паша Девичьев",)))

    def test_a_surname_of_two_letters_counts_only_with_a_capital(self):
        self.each(False, ("Не знаю, придёт ли она.", "Анна Ли"), ("Успеем ли?", "Анна", "Анна Ли"))
        self.each(True, ("Договор у Ли.", "Анна Ли"), ("Не знаю, придёт ли Ли.", "Анна", "Анна Ли"))

    def test_a_surname_in_small_letters_counts_only_for_a_mention_written_so(self):
        self.each(False, ("На улице туман.", "Павел Туман"), ("Опустился туман.", "Павел", "Павел Туман"),
                  ("договор отдали плиткину", "Павел Плиткин"))
        self.each(True, ("Туману отдали договор.", "Павел Туман"), ("ТУМАН подписал.", "Павел", "Павел Туман"),
                  ("договор отдали плиткину", "павел плиткин"),
                  ("Договор отдали Плиткину.", "павел плиткин"))

    def test_what_follows_a_first_name_and_is_no_surname(self):
        self.each(True,
                  ("Павел Иванович прислал счёт.", "Павел Плиткин"),
                  ("Павлу Сергеевичу отдали ключи.", "Павел", "Паша Плиткин"),
                  ("Саша Петровна прислала счёт.", "Саша", "Саша Прорабова"),
                  ("Павла Игорь не застал.", "Павел Плиткин"),
                  ("Павлу Оля отдала ключи.", "Павел", "Паша Плиткин"),
                  ("Павел Backend настроил.", "Павел Плиткин"),
                  ("Павел Jira проверил.", "Павел", "Паша Плиткин"))

    def test_a_surname_of_somebody_else_still_does(self):
        self.each(False,
                  ("Павел Чужаков прислал счёт.", "Павел Плиткин"),
                  ("Павлу Рабиновичу отдали ключи.", "Павел", "Паша Плиткин"),   # ends like a patronymic
                  ("Павел Игорев прислал счёт.", "Павел Плиткин"))              # begins like a name

    def test_code_and_frontmatter_name_nobody(self):
        for body in ("```\nПавел Плиткин\n```", "Поле `Павел` пустое.", "~~~text\nПавлу\n~~~"):
            with self.subTest(body=body):
                self.assertIs(names(body, "Павел Плиткин"), False)
        about = "---\nid: some-note\ntitle: Павел Плиткин о смете\n---\n\n"
        self.assertIs(names("О смете.", "Павел Плиткин", frontmatter=about), False)
        self.assertIs(names("О смете.", "Павел Плиткин", frontmatter=about.replace("\n", "\r\n")), False)

    def test_prose_beside_code_does(self):
        self.assertIs(names("```\nпример\n```\n\nПавел проверил `код`.", "Павел"), True)
        self.assertIs(names("Счёт прислал [[pavel-example|Павел]].", "Павел"), True)
        self.assertIs(names("Павел проверил.", "Павел", frontmatter=""), True)


    def test_the_other_full_name_of_the_key_names_nobody(self):
        self.each(False,
                  ("Александр пришёл.", "Александра"),
                  ("Пришли с Александром.", "Александра"),
                  ("Александра пришла.", "Александр"),
                  ("Пришли с Александрой.", "Александр"),
                  ("Евгений пришёл.", "Евгения"),
                  ("Евгения пришла.", "Евгений"),
                  ("Александр пришёл.", "Саша", "Александра Плиткина"),  # the registry has the full name
                  ("Александра пришла.", "Саша", "Александр Плиткин"))

    def test_a_short_name_and_the_persons_own_forms_still_do(self):
        self.each(True,
                  ("Пришли с Александрой.", "Александра"),
                  ("Пришли с Александром.", "Александр"),
                  ("Сашке отдать ключи.", "Александра"),
                  ("Сашке отдать ключи.", "Александр"),
                  ("Жене отдать ключи.", "Евгения"),
                  ("Александр ушёл, Саша осталась.", "Александра"),
                  ("Александра пришла.", "Саша"),                       # nobody says which Саша
                  ("Александр пришёл.", "Саша", "Саша Плиткин"),
                  ("Станислав пришёл.", "Слава"))                      # one key, but no two people of the table

    def test_a_name_at_the_marker_of_another_mention_is_theirs(self):
        self.each(False,
                  (f"Саша<!--cand:{Y}--> обещал.", "Саша", "Саша Прорабов"),
                  (f"Саша Прорабов<!--cand:{Y}--> обещал.", "Саша", "Саша Прорабов"),
                  (f"Сашке<!--cand:{Y}--> отдать ключи.", "Саша"))

    def test_a_name_beside_it_or_at_the_mentions_own_marker_is_not(self):
        self.each(True,
                  (f"Саша<!--cand:{Y}--> и Саша обещали.", "Саша", "Саша Прорабов"),
                  (f"Саша, Оля<!--cand:{Y}--> обещали.", "Саша"),
                  (f"Оля<!--cand:{Y}--> Саше отдала ключи.", "Саша"),
                  (f"Саша<!--cand:{X}--> обещал.", "Саша", "Саша Прорабов"),
                  ("Саша<!-- проверить --> обещал.", "Саша"))


def note(rel: str, body: str, *pending: str, people=(OWNER,)) -> str:
    """A note that reads like a real one: people and tags of its own already there."""
    note_id = rel.rsplit("/", 1)[1][:-3]
    waiting = "people_pending:\n" + "".join(f"  - {c}\n" for c in pending) if pending else ""
    return (f"---\nid: {note_id}\ntitle: {note_id}\ncreated: 2026-09-12\npeople:\n"
            + "".join(f"  - {p}\n" for p in people) + waiting + f"tags:\n  - note\n---\n\n{body}\n")


class LinkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def base(self, derived: str, first: str = f"Саша<!--cand:{X}--> обещал закончить стяжку.",
             files=(NOTE, DERIVED)) -> PeopleBase:
        b = PeopleBase(self.tmp, body=first + "\n")
        b.write(DERIVED, note(DERIVED, derived, X))
        b.set_buffer([occurrence(files=files)])
        return b

    def attach(self, b, basis="owner", by="resolve", lock="resolve") -> dict:
        code, out = b.core("attach", "--lock", lock, "--candidate", X, "--person", FOREMAN,
                           "--basis", basis, "--by", by)
        self.assertEqual(code, 0, out)
        self.assertEqual(b.check(), {})
        return b.journal()[-1]

    def linked(self, b, rel: str) -> bool:
        text = b.read(rel)
        fields = (FOREMAN in (pl.fm_items(text, "people") or []),
                  f"person/{FOREMAN}" in (pl.fm_items(text, "tags") or []),
                  f"[[{rel.rsplit('/', 1)[1][:-3]}|" in b.read(PROFILE))
        self.assertEqual(len(set(fields)), 1, f"{rel} is linked by halves: {fields}")
        return fields[0]

    def test_a_note_that_does_not_name_the_person_is_released(self):
        b = self.base("План: стяжка до пятницы.")
        d = self.attach(b)
        self.assertEqual(d.get("dropped"), [DERIVED])
        self.assertEqual(b.read(DERIVED), note(DERIVED, "План: стяжка до пятницы."))
        self.assertFalse(self.linked(b, DERIVED))
        self.assertTrue(self.linked(b, NOTE))

    def test_a_note_that_names_the_person_is_linked(self):
        for body in ("Сашке отдать ключи.", "Прорабову отдать ключи."):  # another form; the registry surname
            with self.subTest(body=body), tempfile.TemporaryDirectory() as self.tmp:
                b = self.base(body)
                d = self.attach(b)
                self.assertFalse(d.get("dropped"))
                self.assertTrue(self.linked(b, DERIVED))
                self.assertNotIn("people_pending", b.read(DERIVED))

    def test_a_note_about_a_namesake_is_released(self):
        b = self.base("Саша Фронтендов прислал макет.")
        self.assertEqual(self.attach(b).get("dropped"), [DERIVED])
        self.assertFalse(self.linked(b, DERIVED))

    def test_a_note_about_another_mention_of_the_name_is_released(self):
        """Its only «Саша» is marked as Y's; X only waits in its pending list."""
        for body, dropped in ((f"Саша<!--cand:{Y}--> привезёт смесь.", [DERIVED]),
                              (f"Саша<!--cand:{Y}--> привезёт смесь, а Саша — плитку.", None)):
            with self.subTest(dropped=dropped), tempfile.TemporaryDirectory() as self.tmp:
                b = self.base(body)
                b.write(DERIVED, note(DERIVED, body, X, Y))
                b.set_buffer([occurrence(files=(NOTE, DERIVED)), occurrence(Y, files=(DERIVED,))])
                self.assertEqual(self.attach(b).get("dropped"), dropped)
                self.assertEqual(self.linked(b, DERIVED), dropped is None)
                self.assertEqual(pl.fm_items(b.read(DERIVED), "people_pending"), [Y])

    def test_a_name_in_code_or_frontmatter_alone_does_not_link(self):
        b = self.base("Поле `Саша` пустое.")
        b.write(DERIVED, b.read(DERIVED).replace("title: renovation-plan", "title: Саша и план"))
        self.assertEqual(self.attach(b).get("dropped"), [DERIVED])

    def test_the_first_file_is_linked_without_the_name(self):
        """The record the mention was heard in: a summary may not repeat the name."""
        b = self.base(f"Саша<!--cand:{X}--> придёт.", first="Стяжка будет к пятнице.")
        self.assertFalse(self.attach(b).get("dropped"))
        self.assertTrue(self.linked(b, NOTE))
        self.assertTrue(self.linked(b, DERIVED))

    def test_detach_gives_back_the_same_bytes_and_the_answer_can_be_given_again(self):
        b = self.base("План: стяжка до пятницы.")
        before = {rel: b.read(rel) for rel in (NOTE, DERIVED, PROFILE)}
        self.attach(b)
        after = {rel: b.read(rel) for rel in before}
        code, out = b.core("detach", "--lock", "resolve", "--candidate", X, "--by", "resolve")
        self.assertEqual(code, 0, out)
        self.assertEqual({rel: b.read(rel) for rel in before}, before)
        self.assertEqual(b.check(), {})
        self.attach(b)
        self.assertEqual({rel: b.read(rel) for rel in before}, after)

    def test_an_interrupted_attach_is_finished_the_same_way(self):
        b = self.base("План: стяжка до пятницы.")
        before = {rel: b.read(rel) for rel in (NOTE, DERIVED, PROFILE)}
        self.attach(b)
        after = {rel: b.read(rel) for rel in before}
        for rel, text in before.items():
            b.write(rel, text)
        code, out = b.core("apply-pending", "--lock", "resolve")
        self.assertEqual(code, 0, out)
        self.assertEqual({rel: b.read(rel) for rel in before}, after)
        self.assertEqual(b.check(), {})

    def test_create_follows_the_same_rule(self):
        b = self.base("План: стяжка до пятницы.")
        code, out = b.core("create", "--lock", "resolve", "--id", "sasha-new-example", "--name", "Саша Строителев",
                           "--origin", "personal", "--is-sensitive", "false", "--basis", "owner", "--by", "resolve",
                           "--context-file", b.text_file("context", "Строит."), "--candidate", X)
        self.assertEqual(code, 0, out)
        self.assertEqual(b.journal()[-1].get("dropped"), [DERIVED])
        self.assertEqual(b.read(DERIVED), note(DERIVED, "План: стяжка до пятницы."))
        self.assertEqual(b.check(), {})

    def test_a_first_file_corrected_away_hands_its_exemption_to_nobody(self):
        b = self.base("План: стяжка до пятницы.", files=(NOTE, DERIVED, SECOND))
        b.write(SECOND, note(SECOND, f"Саша<!--cand:{X}--> привёз смесь.", X))
        line = b.read(NOTE).split("\n").index(f"Саша<!--cand:{X}--> обещал закончить стяжку.") + 1
        code, out = b.core("correct", "--lock", "resolve", "--by", "resolve", "--json-file", b.json_file(
            "correct", [{"candidate_id": X, "places": [{"path": NOTE, "line": line}]}]))
        self.assertEqual((code, out["corrected"]), (0, [X]), out)
        corrected = b.read(NOTE)
        d = self.attach(b)
        self.assertEqual(b.read(NOTE), corrected)
        self.assertEqual([self.linked(b, rel) for rel in (NOTE, DERIVED, SECOND)], [False, False, True])
        self.assertIn(DERIVED, d.get("dropped") or [])


class SameBytesTests(unittest.TestCase):
    """An answer given and taken back leaves every file as it was, byte for byte."""
    BODY = f"Саша<!--cand:{X}--> и Саша<!--cand:{Y}--> обещали.\n"

    def base(self, text: str, *cids: str, mentions: str | None = None) -> PeopleBase:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        b = PeopleBase(tmp.name)
        b.set_buffer([occurrence(cid) for cid in cids])
        b.write(NOTE, text)
        if mentions is not None:
            b.write(PROFILE, b.read(PROFILE).replace("- [[old-note|Старая]] — 2026-08-01\n", mentions))
        self.settle(b)
        return b

    def settle(self, b) -> None:
        code, out = b.core("recount", "--lock", "resolve")
        self.assertEqual(code, 0, out)

    def answer(self, b, cid: str) -> None:
        code, out = b.core("attach", "--lock", "resolve", "--candidate", cid, "--person", FOREMAN,
                           "--basis", "owner", "--by", "resolve")
        self.assertEqual(code, 0, out)
        self.assertEqual(b.check(), {})

    def undo(self, b, cid: str) -> None:
        code, out = b.core("detach", "--lock", "resolve", "--candidate", cid, "--by", "resolve")
        self.assertEqual(code, 0, out)
        self.assertEqual(b.check(), {})

    def files(self, b) -> dict[str, str]:
        return {rel: data.decode("utf-8") for rel, data in b.snapshot().items() if rel != JOURNAL}

    def there_and_back(self, b, answered, undone) -> None:
        before = self.files(b)
        for cid in answered:
            self.answer(b, cid)
        self.assertNotEqual(self.files(b), before)
        for cid in undone:
            self.undo(b, cid)
        after = self.files(b)
        self.assertEqual(sorted(after), sorted(before))
        for rel, text in before.items():
            self.assertEqual(after[rel], text, rel)

    # The profile: the line `/minder:mem:process` wrote gives way to ours ----------
    @staticmethod
    def line(note_id: str, title: str = "Встреча по ремонту") -> str:
        return f"- [[{note_id}|{title}]] — 2026-09-11\n"

    def test_a_mention_line_comes_back_to_its_place(self):
        one = note_text(f"Саша<!--cand:{X}--> обещал.\n")
        own, a, c = self.line(NOTE_ID), self.line("a-note"), self.line("c-note")
        for label, mentions in {"between": a + own + c, "first": own + c, "last": a + own, "only": own,
                                "before a blank line": a + own + "\n" + c,
                                "under a blank line": a + "\n" + own + c,
                                "under the second blank line": a + "\n" + c + "\n" + own + self.line("d-note"),
                                "under a repeated line": a + c + a + own + c,
                                "between two repeated lines": a + own + a + c,
                                "in a run of repeated lines": a + a + own + a + a}.items():
            with self.subTest(label):
                self.there_and_back(self.base(one, X, mentions=mentions), (X,), (X,))

    def test_two_lines_come_back_in_their_order(self):
        second = SECOND.rsplit("/", 1)[1][:-3]
        mentions = (self.line("a-note") + self.line(NOTE_ID) + self.line(second, second) + self.line("c-note"))
        for undone in ((X, Y), (Y, X)):
            with self.subTest(undone=undone):
                b = self.base(note_text(f"Саша<!--cand:{X}--> обещал.\n"), X, mentions=mentions)
                b.write(SECOND, note(SECOND, f"Саша<!--cand:{Y}--> привёз смесь.", Y))
                b.set_buffer([occurrence(X), occurrence(Y, files=(SECOND,), record_id=second)])
                self.settle(b)
                self.there_and_back(b, (X, Y), undone)

    def test_a_line_whose_neighbours_changed_still_comes_back(self):
        """The place is gone; the line, and what the owner wrote meanwhile, are not."""
        own, a, c = self.line(NOTE_ID), self.line("a-note"), self.line("c-note")
        b = self.base(note_text(f"Саша<!--cand:{X}--> обещал.\n"), X, mentions=a + own + c)
        self.answer(b, X)
        b.write(PROFILE, b.read(PROFILE).replace(a, "").replace(c, self.line("d-note")))
        self.undo(b, X)
        section = b.read(PROFILE).split("## Упоминания\n", 1)[1]
        self.assertEqual(sorted(filter(None, section.split("\n"))), sorted((own + self.line("d-note")).split("\n")[:-1]))

    # The note: two mentions of one person ------------------------------------------
    ORDERS = tuple((a, u) for a in ((X, Y), (Y, X)) for u in ((X, Y), (Y, X)))

    def test_two_mentions_in_every_order(self):
        plain = note_text(self.BODY, pending=(X, Y))
        people, tags = f"people:\n  - {OWNER}\n", "tags:\n  - meeting\n"
        self.assertIn(people, plain)
        forms = {
            "block lists": plain,
            "flow lists": plain.replace(people, f"people: [{OWNER},z-example]\n")
                               .replace(tags, "tags: [meeting,ремонт]\n"),
            "an empty key": plain.replace(people, "people:\n"),
            "the person already there": note_text(self.BODY, pending=(X, Y), people=(OWNER, FOREMAN, "z-example"),
                                                  tags=(f"person/{FOREMAN}", "meeting")),
        }
        for label, text in forms.items():
            for answered, undone in self.ORDERS:
                with self.subTest(label, answered=answered, undone=undone):
                    self.there_and_back(self.base(text, X, Y), answered, undone)

    def test_undoing_one_of_two_gives_back_the_note_with_the_other(self):
        for first, second in ((X, Y), (Y, X)):
            with self.subTest(second=second):
                b = self.base(note_text(self.BODY, pending=(X, Y)), X, Y)
                self.answer(b, first)
                self.there_and_back(b, (second,), (second,))

    def test_the_first_answer_undone_leaves_the_person_to_the_second(self):
        """The id came with X; Y, answered after it, stands on it."""
        b = self.base(note_text(self.BODY, pending=(X, Y)), X, Y)
        for cid in (X, Y):
            self.answer(b, cid)
        self.undo(b, X)
        self.assertIn(FOREMAN, pl.fm_items(b.read(NOTE), "people"))
        self.assertIn(f"person/{FOREMAN}", pl.fm_items(b.read(NOTE), "tags"))

    # The note: the id has another holder ---------------------------------------------
    def test_an_id_written_by_hand_after_an_undo_stays(self):
        """The first answer brought the id and took it away; the one there now is the owner's."""
        b = self.base(note_text(f"Саша<!--cand:{X}--> обещал.\n"), X)
        self.answer(b, X)
        self.undo(b, X)
        text = pl.fm_add(b.read(NOTE), "people", FOREMAN)
        b.write(NOTE, pl.fm_add(text, "tags", f"person/{FOREMAN}"))
        self.settle(b)
        self.there_and_back(b, (X,), (X,))

    def test_an_id_the_note_lacked_beside_an_earlier_link_leaves_again(self):
        """The conversion linked Y in the text and wrote neither list, or only `people:`."""
        for people in ((OWNER,), (OWNER, FOREMAN)):
            with self.subTest(people=people):
                b = self.base(note_text(f"[[{FOREMAN}|Саша]]<!--cand:{Y}--> и Саша<!--cand:{X}--> обещали.\n",
                                        people=people), X, Y)
                b.set_journal(legacy_creates() + [decision("attach", cid=Y, target=FOREMAN, basis="legacy",
                                                           by="backfill")])
                self.assertEqual(b.check(), {})
                self.there_and_back(b, (X,), (X,))

    def test_an_id_the_note_lacked_beside_a_plain_link_leaves_again(self):
        for link in (f"[[{FOREMAN}|Саша]]", f"[[{FOREMAN}]]", f"**@{FOREMAN}**"):
            for body in (f"Саша<!--cand:{X}--> обещал. {link} вернулся.\n",
                         f"{link} вернулся. Саша<!--cand:{X}--> обещал.\n"):
                with self.subTest(body=body):
                    self.there_and_back(self.base(note_text(body), X), (X,), (X,))

    def test_an_id_that_stood_beside_a_plain_link_stays(self):
        b = self.base(note_text(f"Саша<!--cand:{X}--> обещал. [[{FOREMAN}|Саша]] вернулся.\n",
                                people=(OWNER, FOREMAN), tags=("meeting", f"person/{FOREMAN}")), X)
        self.there_and_back(b, (X,), (X,))

    def test_a_link_written_after_the_answer_keeps_the_id(self):
        b = self.base(note_text(f"Саша<!--cand:{X}--> обещал.\n"), X)
        self.answer(b, X)
        b.write(NOTE, b.read(NOTE) + f"\n[[{FOREMAN}|Саша]] вернулся.\n")
        self.undo(b, X)
        self.assertIn(FOREMAN, pl.fm_items(b.read(NOTE), "people"))


class LinkIsASurfaceTests(unittest.TestCase):
    """A mention whose only place was `people_pending:` leaves no marker behind: once
    attached, the person in `people:` of that file is where it lives."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.b = PeopleBase(tmp.name, body="Стяжка будет к пятнице.\n")
        code, out = self.b.core("attach", "--lock", "resolve", "--candidate", X, "--person", FOREMAN,
                                "--basis", "owner", "--by", "resolve")
        self.assertEqual(code, 0, out)

    def test_the_person_in_people_is_the_surface(self):
        self.assertEqual(self.b.check(), {})
        self.assertNotIn("occurrence-without-surface", self.b.check(scope="files", files=[NOTE]))

    def test_so_is_the_person_they_were_merged_into(self):
        b = self.b
        lines = [line for line in b.read(REG).split("\n") if not line.startswith(f"| {FOREMAN} |")]
        at = lines.index("| Old ID | Kind | Successor | Date | Reason |") + 2
        lines.insert(at, f"| {FOREMAN} | merge | {FRONTEND} | 2026-09-20 | один человек |")
        b.write(REG, "\n".join(lines))
        b.write(NOTE, b.read(NOTE).replace(FOREMAN, FRONTEND))
        self.assertNotIn("occurrence-without-surface", b.check())

    def test_neither_a_marker_nor_the_person_is_still_reported(self):
        b = self.b
        b.write(NOTE, b.read(NOTE).replace(f"  - {FOREMAN}\n", f"  - {FRONTEND}\n"))  # somebody else is there
        self.assertEqual(b.check().get("occurrence-without-surface"), [X])
        self.assertEqual(b.check(scope="files", files=[NOTE]).get("occurrence-without-surface"), [X])

    def test_an_open_mention_is_not_covered_by_the_people_of_the_note(self):
        b = self.b
        code, out = b.core("detach", "--lock", "resolve", "--candidate", X, "--by", "resolve")
        self.assertEqual(code, 0, out)
        self.assertEqual(b.check(), {})
        b.write(NOTE, pl.fm_add(pl.fm_remove(b.read(NOTE), "people_pending", X), "people", FOREMAN))
        self.assertEqual(b.check().get("occurrence-without-surface"), [X])


class ConversionTests(unittest.TestCase):
    def files(self, derived: str, name="Петя", extra: str = "") -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.write(DERIVED, f"---\nid: renovation-plan\nlayer: knowledge\ncreated: 2026-09-12\n{extra}"
                             f"extracted_from: {NOTE_ID}\n---\n\n{derived}\n")
            b.legacy_buffer([legacy_line(name=name, quote=f"{name} привёз плитку.")])
            b.stage("B1")
            [occ] = b.schema2()
            return occ["files"]

    def test_a_derived_note_that_names_nobody_is_no_file_of_the_mention(self):
        for body, extra in (("План: плитка.", ""), ("План.", "title: Петя и плитка\n"), ("Поле `Петя`.", "")):
            with self.subTest(body=body, extra=extra):
                self.assertEqual(self.files(body, extra=extra), [NOTE])

    def test_a_derived_note_that_names_the_person_is(self):
        for body, name in (("Пётр привезёт плитку.", "Петя"), ("Плиткину позвонить.", "Петя Плиткин")):
            with self.subTest(body=body):
                self.assertEqual(self.files(body, name), [NOTE, DERIVED])

    def test_the_record_is_always_a_file_of_the_mention(self):
        self.assertEqual(self.files("План: плитка.", "Вася"), [NOTE])  # the record's text has no Вася


class LegacyAttachTests(unittest.TestCase):
    """The conversion's attach over an occurrence an earlier conversion wrote with
    every derived note among its files."""

    def base(self, tmp, derived: str) -> BackfillBase:
        b = BackfillBase(tmp, body="Привёз плитку.\n")
        b.write(NOTE, note_text("Привёз плитку.\n", pending=()))
        b.write(DERIVED, note(DERIVED, derived))
        b.set_buffer([occurrence(PETYA, files=(NOTE, DERIVED), source=SOURCE, name_written="Петя",
                                 name_display="Петя", quote="Петя привёз плитку.", proposed_id=None,
                                 proposal_evidence=None, suggested_ids=[], captured_by="backfill")])
        return b

    def people(self, b, rel: str) -> bool:
        return FRONTEND in pl.fm_items(b.read(rel), "people")

    def test_only_the_record_and_the_notes_that_name_the_person(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp, "План: плитка.")
            before = b.read(DERIVED)
            pb.legacy_attach(b.root, PETYA, FRONTEND)
            self.assertEqual((self.people(b, NOTE), b.read(DERIVED)), (True, before))
            d = b.journal()[-1]
            self.assertEqual((d["action"], d["basis"], d.get("dropped")), ("attach", "legacy", [DERIVED]))
            self.assertNotIn("decision-not-applied", b.check())
            self.assertNotIn("decision-drift", b.check())

    def test_a_note_that_names_the_person_is_linked(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp, "Петру позвонить.")
            pb.legacy_attach(b.root, PETYA, FRONTEND)
            self.assertEqual((self.people(b, NOTE), self.people(b, DERIVED)), (True, True))
            self.assertFalse(b.journal()[-1].get("dropped"))

    def test_the_surname_of_the_person_links_a_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp, "Фронтендову позвонить.")
            pb.legacy_attach(b.root, PETYA, FRONTEND)
            self.assertTrue(self.people(b, DERIVED))

    def test_taking_the_answer_back_leaves_a_note_it_never_touched(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp, "План: плитка.")
            before = b.read(DERIVED)
            pb.legacy_attach(b.root, PETYA, FRONTEND)
            code, out = b.core("detach", "--lock", "resolve", "--candidate", PETYA, "--by", "resolve")
            self.assertEqual(code, 0, out)
            self.assertEqual((self.people(b, NOTE), b.read(DERIVED)), (False, before))


if __name__ == "__main__":
    unittest.main()
