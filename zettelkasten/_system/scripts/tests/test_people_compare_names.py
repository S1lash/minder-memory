"""One comparison of names: `compare_names`, `first_keys`, `recognize` and the data
they read (`name_variants.template.yaml`).

A short name serves several full names («Слава»), and two full names of different
people share a short one («Александр», «Александра»). The first must reach every
person it may stand for; the second must reach the owner as a question.

Every name is invented. The comparison runs on variant data written per test; the
shipped table is read only by the class that checks the table itself.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import tests._fixture  # noqa: F401  (puts scripts/ on sys.path)
import people_lib as pl  # type: ignore

SCRIPTS = Path(__file__).resolve().parents[1]
TEMPLATE = SCRIPTS / "name_variants.template.yaml"

DATA = """\
groups:
  aleksandr: [александр, александра, саша, саня, сашка, aleksandr, alexander, alexandra]
  evgeniy: [евгений, евгения, женя]
  vyacheslav: [вячеслав]
  stanislav: [станислав, стас]
  prokhor: [прохор, проша]
  olga: [ольга, оля]
shared:
  слава: [vyacheslav, stanislav]
  славик: [vyacheslav, stanislav]
distinct:
  - [[александр, aleksandr, alexander], [александра, aleksandra, alexandra]]
  - [[евгений], [евгения]]
surname_endings:
  ru: [skaya, skiy, ova, eva, ov, ev, in, a]
inflection_endings:
  ru: [а, я, у, ю, ы, и, е, ой, ей, ом, ем, ым, им]
"""


def _write(path: Path, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def load(template: str = DATA, local: str | None = None) -> pl.NameVariants:
    with tempfile.TemporaryDirectory() as tmp:
        _write(Path(tmp) / TEMPLATE.name, template)
        if local is not None:
            _write(Path(tmp) / "name_variants.local.yaml", local)
        return pl.load_name_variants(Path(tmp))


def shipped(local: str | None = None) -> pl.NameVariants:
    """The shipped table, without the additions this clone's owner may have."""
    return load(TEMPLATE.read_text(encoding="utf-8"), local)


V = load()


def person(name: str, *aliases: str, pid: str = "someone-example") -> pl.PersonRecord:
    return pl.PersonRecord(pid, name, aliases=tuple(aliases))


def compare(written: str, who: pl.PersonRecord, variants=V):
    first, _, surname = written.partition(" ")
    return pl.compare_names(first, surname or None, who, variants)


class FirstKeysTests(unittest.TestCase):
    def test_the_stored_key_comes_first_and_is_first_key(self):
        for form in ("Слава", "славик", "Саша", "Станислав"):
            with self.subTest(form=form):
                keys = pl.first_keys(form, V)
                self.assertIsInstance(keys, tuple)
                self.assertEqual(keys[0], pl.first_key(form, V))

    def test_a_shared_short_name_has_every_key_in_the_listed_order(self):
        self.assertEqual(pl.first_keys("Слава", V), ("vyacheslav", "stanislav"))

    def test_a_full_name_keeps_one_key(self):
        self.assertEqual(pl.first_keys("Станислав", V), ("stanislav",))
        self.assertEqual(pl.first_keys("Вячеслав", V), ("vyacheslav",))

    def test_a_name_no_table_knows_is_its_own_key(self):
        self.assertEqual(pl.first_keys("Добрыня", V), ("dobrynya",))
        self.assertEqual(pl.first_keys("Слава", pl.NameVariants.empty()), ("slava",))


class CompareNamesTests(unittest.TestCase):
    def test_same(self):
        for written, name in (
                ("Саша Примеров", "Саша Примеров"),
                ("Александр Примерова", "Александр Примеров"),  # a surname in another case
                ("Александра Примерова", "Саша Примерова"),     # one side is short: nothing contradicts
                ("Женя Примерова", "Евгения Примерова"),
                ("Слава Примеров", "Станислав Примеров"),       # through the second key
                ("Слава Примеров", "Вячеслав Примеров"),
                ("Alexander Primerov", "Александр Примеров"),   # one full name, two alphabets
                ("Добрыня Примеров", "Добрыня Примеров")):      # in no table
            with self.subTest(written=written, name=name):
                self.assertEqual(compare(written, person(name)), "same")

    def test_ask_when_two_full_names_of_different_people_would_be_same(self):
        for written, name in (
                ("Александра Примерова", "Александр Примеров"),
                ("Александр Примеров", "Александра Примерова"),
                ("Alexandra Primerova", "Александр Примеров"),
                ("Евгения Примерова", "Евгений Примеров")):
            with self.subTest(written=written, name=name):
                self.assertEqual(compare(written, person(name)), "ask")

    def test_possible_when_the_rest_does_not_decide(self):
        for written, name in (
                ("Саша", "Александр Примеров"),
                ("Саша Примеров", "Саша Другов"),
                ("Александра Другова", "Александр Примеров"),   # nothing would be same: no question
                ("Прохор Примеров", "Прохор"),
                ("Слава", "Станислав Примеров")):
            with self.subTest(written=written, name=name):
                self.assertEqual(compare(written, person(name)), "possible")

    def test_none_when_the_first_names_share_no_key(self):
        for written, name in (
                ("Оля Примерова", "Александр Примеров"),
                ("Станислав Примеров", "Вячеслав Примеров"),    # «Слава» is short for both, they are not one
                ("Оля", "Прохор")):
            with self.subTest(written=written, name=name):
                self.assertIsNone(compare(written, person(name)))

    def test_an_alias_equal_to_the_whole_name_is_same(self):
        who = person("Прохор Кузнецов", "Жёлудь Дубов")
        self.assertEqual(compare("Желудь Дубов", who), "same")
        self.assertIsNone(compare("Желудь Соснов", who))

    def test_an_alias_of_two_words_is_compared_as_a_name(self):
        who = person("Александр Прорабов", "Саша Бригадиров")
        self.assertEqual(compare("Сашка Бригадиров", who), "same")

    def test_an_alias_of_one_word_decides_nothing_about_a_surname(self):
        self.assertEqual(compare("Сашка Бригадиров", person("Александр Прорабов", "Саша")), "possible")
        self.assertEqual(compare("Саша Бригадиров", person("Александр Прорабов", "Бригадиров")), "possible")

    def test_an_alias_does_not_make_two_full_names_one_person(self):
        who = person("Саша Новая", "Александра Примерова")
        self.assertEqual(compare("Александр Примеров", who), "ask")
        self.assertEqual(compare("Саня Примерова", who), "same")

    def test_an_alias_equal_to_the_whole_name_wins_over_the_question(self):
        """The owner has already answered about this very spelling."""
        who = person("Александр Примеров", "Александра Примерова")
        self.assertEqual(compare("Александра Примерова", who), "same")

    def test_a_near_alias_answers_only_when_the_persons_own_first_name_agrees(self):
        """The surnames of the people here say nothing: only the alias fits the mention."""
        for written, name, alias, expected in (
                ("Александра Примерова", "Александр Другов", "Саша Примерова", "ask"),
                ("Евгений Примеров", "Евгения Другова", "Женя Примеров", "ask"),
                ("Сашка Примеров", "Прохор Кузнецов", "Саша Примеров", "possible"),
                ("Александр Примеров", "Оля Другова", "Саша Примеров", "possible"),
                ("Сашка Примеров", "Александр Другов", "Саша Примеров", "same"),
                ("Александр Примеров", "Саня Другов", "Саша Примеров", "same"),
                ("Слава Примеров", "Станислав Другов", "Стас Примеров", "same"),
                ("Саша Примеров", "Прохор Кузнецов", "Саша Примеров", "same")):   # the whole name
            with self.subTest(written=written, name=name):
                who = person(name, alias)
                self.assertEqual(compare(written, who), expected)
                out = pl.recognize([who], written, surname=written.split()[-1], variants=V)
                self.assertEqual((out["exact"], out["ask"]),
                                 ([who.id] if expected == "same" else [], [who.id] if expected == "ask" else []))

    def test_an_alias_of_another_spelling_does_not(self):
        who = person("Александр Примеров", "Саша Примерова", "Александра Другова")
        self.assertEqual(compare("Александра Примерова", who), "ask")


class SurnameOfTheOtherSexTests(unittest.TestCase):
    """«Саша» is short for a man's name and a woman's; the surname tells which. The
    shipped table is in force: the endings are its own."""

    @classmethod
    def setUpClass(cls):
        cls.table = shipped()

    def each(self, expected: str, *pairs) -> None:
        for pair in pairs:
            for written, name in (pair, pair[::-1]):
                with self.subTest(written=written, name=name):
                    self.assertEqual(compare(written, person(name), self.table), expected)

    def test_a_short_name_beside_it_is_a_question(self):
        self.each("ask",
                  ("Саша Примерова", "Александр Примеров"),
                  ("Саша Примеров", "Александра Примерова"),
                  ("Женя Калинина", "Евгений Калинин"),
                  ("Женя Залесский", "Евгения Залесская"),
                  ("Саша Примерова", "Саша Примеров"),              # short on both sides
                  ("Sasha Primerova", "Alexander Primerov"),
                  ("Sasha Zalesskiy", "Alexandra Zalesskaya"),
                  ("Саша Примерова", "Alexander Primerov"))         # two alphabets

    def test_a_surname_of_the_same_sex_is_not(self):
        self.each("same",
                  ("Саша Примерова", "Александра Примерова"),
                  ("Женя Залесский", "Евгений Залесский"),
                  ("Sasha Primerova", "Александра Примерова"))

    def test_a_surname_that_shows_no_sex_is_not(self):
        self.each("same",
                  ("Саша Коваленко", "Александр Коваленко"), ("Саша Коваленко", "Александра Коваленко"),
                  ("Женя Оганян", "Евгений Оганян"), ("Женя Оганян", "Евгения Оганян"),
                  ("Sasha Miller", "Alexander Miller"), ("Sasha Miller", "Alexandra Miller"),
                  ("Саша Дубина", "Александр Дубина"))              # one surname, ending and all

    def test_a_key_of_one_full_name_asks_nothing(self):
        self.each("same", ("Слава Примерова", "Станислав Примеров"), ("Оля Примеров", "Ольга Примерова"))

    def test_recognition_asks_about_everybody(self):
        people = [person("Александр Примеров", pid="a"), person("Александра Примерова", pid="b")]
        out = pl.recognize(people, "Саша", surname="Примерова", variants=self.table)
        self.assertEqual((out["exact"], out["ask"]), ([], ["a", "b"]))
        out = pl.recognize(people[1:], "Саша", surname="Примерова", variants=self.table)
        self.assertEqual((out["exact"], out["ask"]), (["b"], []))

    def test_an_alias_equal_to_the_whole_name_still_answers(self):
        self.assertEqual(compare("Саша Примерова", person("Александр Примеров", "Саша Примерова"), self.table), "same")


class RecognizeTests(unittest.TestCase):
    def recognize(self, people, name, surname=None, dismissed=()):
        return pl.recognize(people, name, surname=surname, dismissed_keys=dismissed, variants=V)

    def test_the_answer_has_four_fields(self):
        out = self.recognize([person("Саша Примеров", pid="a")], "Саша", "Примеров")
        self.assertEqual(out, {"exact": ["a"], "compatible": ["a"], "dismissed_repeat": False, "ask": []})

    def test_a_question_empties_exact_and_names_everybody(self):
        people = [person("Александр Примеров", pid="a"), person("Саша Примерова", pid="b"),
                  person("Саша Другова", pid="c")]
        out = self.recognize(people, "Александра", "Примерова")
        self.assertEqual((out["exact"], sorted(out["ask"])), ([], ["a", "b"]))
        self.assertEqual(out["compatible"], ["a", "b", "c"])

    def test_the_same_registry_answers_a_short_name(self):
        people = [person("Александр Примеров", pid="a"), person("Саша Другова", pid="c")]
        out = self.recognize(people, "Саша", "Примеров")
        self.assertEqual((out["exact"], out["ask"]), (["a"], []))

    def test_a_name_comes_before_somebody_elses_alias(self):
        people = [person("Прохор Кузнецов", "Саша Примеров", pid="a"), person("Александр Примеров", pid="b")]
        self.assertEqual(self.recognize(people, "Саша", "Примеров")["exact"], ["b"])
        self.assertEqual(self.recognize(people, "Саша Примеров", "Примеров")["exact"], ["b"])

    def test_an_alias_answers_when_no_name_does(self):
        people = [person("Прохор Кузнецов", "Саша Примеров", pid="a"), person("Александр Другов", pid="b")]
        self.assertEqual(self.recognize(people, "Саша Примеров", "Примеров")["exact"], ["a"])

    def test_the_owners_own_answer_makes_the_person_exact(self):
        out = self.recognize([person("Александр Примеров", "Александра Примерова", pid="a")],
                             "Александра Примерова", "Примерова")
        self.assertEqual((out["exact"], out["ask"]), (["a"], []))
        out = self.recognize([person("Александр Примеров", "Саша Примерова", pid="a")],
                             "Александра Примерова", "Примерова")
        self.assertEqual((out["exact"], out["ask"]), ([], ["a"]))

    def test_a_bare_first_name_is_never_exact(self):
        people = [person("Саша Примеров", "Саша", pid="a")]
        out = self.recognize(people, "Саша")
        self.assertEqual((out["exact"], out["ask"], out["compatible"]), ([], [], ["a"]))

    def test_somebody_elses_alias_does_not_settle_a_question(self):
        people = [person("Прохор Кузнецов", "Александра Примерова", pid="a"),
                  person("Александр Примеров", pid="b")]
        out = self.recognize(people, "Александра Примерова", "Примерова")
        self.assertEqual((out["exact"], sorted(out["ask"])), ([], ["a", "b"]))

    def test_two_people_of_one_name_are_both_exact(self):
        people = [person("Саша Примеров", pid="a"), person("Александр Примеров", pid="b")]
        self.assertEqual(self.recognize(people, "Саша", "Примеров")["exact"], ["a", "b"])

    def test_a_shared_short_name_with_one_and_with_two_people(self):
        one = [person("Станислав Примеров", pid="s")]
        two = one + [person("Вячеслав Примеров", pid="v")]
        self.assertEqual(self.recognize(one, "Слава", "Примеров")["exact"], ["s"])
        self.assertEqual(self.recognize(two, "Слава", "Примеров")["exact"], ["s", "v"])
        self.assertEqual(self.recognize(two, "Слава")["compatible"], ["s", "v"])
        self.assertEqual(self.recognize(two, "Станислав")["compatible"], ["s"])

    def test_a_dismissal_stored_under_an_old_key_still_holds(self):
        """«sashka|primer» was written before the table knew the form «сашка»."""
        self.assertTrue(self.recognize([], "Сашка", "Примеров", {"sashka|primer"})["dismissed_repeat"])
        self.assertTrue(self.recognize([], "Саша", "Примеров", {"aleksandr|primer"})["dismissed_repeat"])

    def test_an_old_key_speaks_only_for_its_own_name(self):
        for stored in ("sashka|drug", "prosha|primer", "olga|primer"):
            with self.subTest(stored=stored):
                self.assertFalse(self.recognize([], "Сашка", "Примеров", {stored})["dismissed_repeat"])


class LocalFileTests(unittest.TestCase):
    def test_a_group_inside_one_engine_group_is_redundant_and_silent(self):
        v = load(local="groups:\n  sasha: [саша, саня]\n")
        self.assertEqual(v.invalid, [])
        self.assertEqual(pl.first_key("Саша", v), "aleksandr")
        self.assertEqual(pl.first_key("Александр", v), "aleksandr")

    def test_a_group_that_splits_an_engine_group_is_reported(self):
        for name, local in (("a form of the engine beside a new one", "groups:\n  sasha: [саша, сашок]\n"),
                            ("forms of two engine groups", "groups:\n  gang: [саша, оля]\n")):
            with self.subTest(name):
                v = load(local=local)
                self.assertTrue(v.invalid)
                self.assertIn("name_variants.local.yaml", v.invalid[0])
                self.assertEqual(pl.first_key("Саша", v), "aleksandr")

    def test_new_forms_and_new_groups_of_the_owner_are_taken(self):
        v = load(local="groups:\n  prokhor: [прошка]\n  dobrynya: [добрыня, доба]\n")
        self.assertEqual(v.invalid, [])
        self.assertEqual((pl.first_key("Прошка", v), pl.first_key("Доба", v)), ("prokhor", "dobrynya"))


# The forms the table gains, as listed for it: `key: forms`. A row may name its key by
# a form already in the table. A shared short name stands in SHARED and in no group.
ADDED = """
aleksandr: шурик, сашка, сашуля, санёк, sashka
aleksey: алёшка, лёшка, лёшик, leha, lyosha, lyokha, lyoha, alyosha, aleksei
anastasiya: настюша, настёна, настька, anastasiia
andrey: андрюха, андрейка, andrii
anna: анюта, анька, аннушка, анечка, нюра, anyuta
artem: тёма, тёмка, tema, tyoma, artyem
vadim: вадик, вадя, вадька, vadik, vadya
vasiliy: васёк, васька, vasilii, vasili
viktor: витёк, витька, витюша, viktor
vitaliy: виталя, vitalii, vitali, vitalya
vladimir: вован, вовка, вовчик, володька, volodya, vladimir
galina: галка, галочка
darya: дашка, дашуля, daria, dariya, dariia
dmitriy: димон, димка, димыч, митя, dmitri, dmitrii, dimon, mitya
evgeniy: женька, evgenii, evgenia, evgeniya, evgeniia, yevgeny, yevgeniy
ekaterina: катька, катюша, катерина, katerina
elena: ленка, леночка, yelena
ivan: ванька, ванёк
irina: ирка, ириша, иришка, irisha
kirill: кирюха, кирюша, kiryukha, kiryusha
konstantin: костик, костян, kostik
lyudmila: людка, люся, ludmila, lyudmyla, luda
maksim: максимка, максон, maksym, maksimka
mariya: марья, маруся, машка, машенька, мария, mariia, maryia, masha
mikhail: миха, мишаня, мишка, mikha
natalya: наташка, наталия, nataliya, nataliia
nikolay: колян, колька, nikolaj, kolyan
olga: олька, оленька, olha
pavel: пашка, павлик, pavlik, pashka
petr: петька, петруха
roman: ромка, ромчик, romka
svetlana: светка, svetka
sergey: серёжка, серж, sergii, seryozha, seryoga
таня: танька, танюша, tatiyana, tetiana
timofey: тимоха, тимоша, timofei, timofej
yuliya: юлька, юляша, yuliia, julya, iuliia
yuriy: юрик, юрка, yurii, iurii, yurik
anatoliy: анатолий, толя, толик, anatoly, anatolii, tolya, tolik
angelina: ангелина, angelina
anton: антон, антоха, антошка, anton
antonina: антонина, тоня, antonina, tonya
arkadiy: аркадий, аркаша, arkadiy, arkady, arkasha
boris: борис, боря, борька, boris, borya
valeriy: валерий, валера, valeriy, valery, valeri, valera
valeriya: валерия, лера, valeriya, valeria, valeriia, lera
varvara: варвара, варя, varvara, varya
veniamin: вениамин, веня, veniamin, venya
viktoriya: виктория, вика, викуля, viktoriya, viktoria, victoria, viktoriia, vika
vladislava: владислава, влада, vladislava, vlada
vsevolod: всеволод, сева, vsevolod, seva
gennadiy: геннадий, гена, gennadiy, gennady, gennadii, gena
georgiy: георгий, жора, georgiy, georgy, georgii, zhora
grigoriy: григорий, гриша, гришка, grigoriy, grigory, grigorii, grisha
daniil: даниил, данил, данила, даня, daniil, danil, danila, danya
egor: егор, егорка, egor, yegor
elizaveta: елизавета, лиза, elizaveta, liza, lizaveta
eduard: эдуард, eduard
zinaida: зинаида, зина, zinaida, zina
innokentiy: иннокентий, кеша, innokentiy, innokenty, kesha
kseniya: ксения, ксюша, ксю, ksenia, kseniya, kseniia, ksyusha
leonid: леонид, лёня, leonid, lenya, lyonya
lev: лев, лёва, lev, leva, lyova
lidiya: лидия, лида, lidiya, lidia, lida
lyubov: любовь, люба, lyubov, lubov, lyuba, luba
margarita: маргарита, рита, марго, margarita, rita, margo
nadezhda: надежда, надя, надюша, nadezhda, nadya, nadia
oksana: оксана, oksana, oxana
polina: полина, поля, polina, polya
raisa: раиса, рая, raisa, raya
rodion: родион, родя, rodion, rodya
rostislav: ростислав, ростик, rostislav, rostik
semen: семён, сёма, semen, semyon, sema, syoma
sofya: софья, софия, соня, sofya, sofia, sofiya, sofiia, sonya
stepan: степан, стёпа, стёпка, stepan, stepa, styopa
tamara: тамара, тома, tamara, toma
ulyana: ульяна, уля, ulyana, uliana, ulya
fedor: фёдор, федя, федька, fedor, fyodor, fedya
filipp: филипп, филя, filipp, philipp, filya
yakov: яков, яша, yakov, yasha
yaroslav: ярослав, ярик, yaroslav, iaroslav, yarik
valentin: валентин, valentin
timur: тимур, timur
alena: алёна, алена, alena, alyona, aliona
"""

_SLAVA = "vyacheslav stanislav yaroslav rostislav svyatoslav vladislav mstislav"
SHARED = {
    "слава": _SLAVA, "slava": _SLAVA, "славик": _SLAVA,
    "валя": "valentina valentin", "valya": "valentina valentin",
    "тима": "timofey timur", "лёнька": "elena leonid", "ксюша": "kseniya oksana",
    "ася": "anastasiya anna", "стася": "anastasiya stanislav", "гоша": "georgiy egor igor",
    "лина": "alina angelina", "лика": "anzhelika lidiya", "алик": "aleksandr albert oleg",
    "ника": "nikita veronika", "тёма": "artem artemiy",
}


def added() -> list[tuple[str, str]]:
    rows = ADDED.replace("\n  ", " ").strip().split("\n")
    return [(key, form.strip()) for key, _, forms in (row.partition(":") for row in rows)
            for form in forms.split(",")]


class ShippedTableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.v = shipped()

    def test_every_listed_form_has_its_key(self):
        wrong = {form: pl.first_key(form, self.v) for key, form in added()
                 if form not in SHARED and pl.first_key(form, self.v) != pl.first_key(key, self.v)}
        self.assertEqual(wrong, {})

    def test_every_shared_form_has_its_keys_in_order(self):
        for form, keys in SHARED.items():
            with self.subTest(form=form):
                self.assertEqual(pl.first_keys(form, self.v), tuple(keys.split()))

    def test_a_full_name_reaches_the_short_one_through_its_own_key(self):
        """Some keys of `shared` have no group: the name is its own key."""
        for name, short in (("Мстислав", "Слава"), ("Анжелика", "Лика"), ("Вероника", "Ника"), ("Артемий", "Тёма"), ("Алина", "Лина")):
            with self.subTest(name=name):
                self.assertIn(pl.first_key(name, self.v), pl.first_keys(short, self.v))

    def test_the_table_contradicts_itself_nowhere(self):
        self.assertEqual(self.v.invalid, [])

    def test_the_forms_known_before_keep_their_key(self):
        for form, key in (("Саша", "aleksandr"), ("Женя", "evgeniy"), ("Тёма", "artem"), ("Слава", "vyacheslav"),
                          ("Валя", "valentina"), ("Тима", "timofey"), ("Влад", "vladislav")):
            self.assertEqual(pl.first_key(form, self.v), key)

    def test_the_two_pairs_that_ask(self):
        for man, woman, short in (("Александр", "Александра", "Саша"), ("Евгений", "Евгения", "Женя")):
            with self.subTest(man=man):
                self.assertEqual(compare(f"{woman} Примерова", person(f"{man} Примеров"), self.v), "ask")
                self.assertEqual(compare(f"{man} Примеров", person(f"{woman} Примерова"), self.v), "ask")
                for full in (man, woman):
                    self.assertEqual(compare(f"{short} Примеров", person(f"{full} Примеров"), self.v), "same")

    def test_spellings_of_one_full_name_do_not_ask(self):
        for a, b in (("Наталья", "Наталия"), ("Alexander", "Александр"), ("Evgeny", "Евгений")):
            with self.subTest(a=a):
                self.assertEqual(compare(f"{a} Примеров", person(f"{b} Примеров"), self.v), "same")

    def test_the_mirror_is_byte_identical(self):
        self.assertEqual((SCRIPTS / "name_variants.yaml").read_bytes(), TEMPLATE.read_bytes())


if __name__ == "__main__":
    unittest.main()
