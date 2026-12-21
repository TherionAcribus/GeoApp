"""Tests du plugin language_games.

Les exemples allemands et anglais viennent de la page « Spielsprachen » de
kryptografie.de ; les exemples français (javanais, louchebem) sont les
mots classiques de ces argots.
"""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

LanguageGamesPlugin = load_plugin_class(__file__)
MODULE = load_plugin_module(__file__)


def _decode(text: str, game: str = "auto"):
    return LanguageGamesPlugin().execute({"text": text, "game": game})


def _best(text: str, game: str = "auto") -> str:
    result = _decode(text, game)
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]["text_output"]


def _best_game(text: str) -> str:
    return _decode(text)["results"][0]["parameters"]["game"]


@pytest.mark.parametrize("encoded, plain, game", [
    ("Abausnabahmeben bebestäbätibigeben dibie Rebegebel.", "Ausnahmen bestätigen die Regel.", "b_sprache"),
    ("Solewo hölewört silewich dielewie Lölewöffelewelspralewachelewe alewan.",
     "So hört sich die Löffelsprache an.", "loeffelsprache"),
    ("Dihidefiehedefes ihidefist dihidefiehedefe Hühühdefüneheedefersprahadefachehedefe.",
     None, "huehnersprache"),
    ("Kokalollole Boblolomomqoquisostot kokenonnontot dodie", "Kalle Blomquist kennt die", "raeubersprache"),
    ("thabis waboabuld babe nabot abeabasaby tabo rabeabad", "this would be not easy to read", "turkey_irish"),
    ("Wophopy isop itop sopo hoparopdop topo ropeadop tophopisop sopenoptopenopsope?",
     "Why is it so hard to read this sentense?", "opish"),
    ("Inyay ethay isssway alpsyay iingskay isyay ayay ommoncay ortspay.",
     "In the swiss alps skiing is a common sport.", "pig_latin"),
    ("Schweineifeizenefer Kinifindenefer", "Schweizer Kinder", "graefnisch"),
    ("Serbse ärbse terbse zerbse erbse", "Sätze", "erbsensprache"),
])
def test_kryptografie_examples_are_recognised(encoded, plain, game) -> None:
    result = _decode(encoded)
    assert result["results"][0]["parameters"]["game"] == game
    if plain is not None:
        assert result["results"][0]["text_output"] == plain


def test_huehnersprache_word() -> None:
    assert _best("ihidefist dihidefiehedefe", "huehnersprache") == "ist die"


def test_javanais() -> None:
    assert _best("bavonjavour") == "bonjour"
    # le « av » d'origine n'est pas confondu avec l'infixe
    assert _best("lavavavabavo avavavion", "javanais") == "lavabo avion"
    assert MODULE.GAMES["javanais"].encode("Avion") == "Avavavion"


def test_f_and_p_languages() -> None:
    assert _best("bofonjoufour") == "bonjour"
    assert _best("capasapa", "p_language") == "casa"


def test_louchebem() -> None:
    assert _best("loucherbem loufoque", "louchebem") == "boucher fou"
    assert _best("en loucedé", "louchebem") == "en douce"
    assert MODULE.GAMES["louchebem"].encode("boucher") == "loucherbem"


def test_pig_latin_unknown_word_and_vowel_start() -> None:
    assert _best("Eocachersgay oundfay ethay eggay", "pig_latin") == "Geocachers found the egg"


SENTENCES = {
    "fr": "Les géocacheurs trouvent la boîte cachée sous le pont",
    "en": "The geocachers found the hidden box under the bridge",
}


@pytest.mark.parametrize("game", list(MODULE.GAMES))
def test_round_trip(game) -> None:
    sentence = SENTENCES["en" if game == "pig_latin" else "fr"]
    encoded = LanguageGamesPlugin().execute({"text": sentence, "game": game, "mode": "encode"})
    assert encoded["status"] == "ok"
    assert encoded["results"][0]["text_output"] != sentence
    assert _best(encoded["results"][0]["text_output"], game) == sentence


@pytest.mark.parametrize("game", ["javanais", "b_sprache", "f_language", "raeubersprache", "turkey_irish"])
def test_auto_finds_the_game_of_an_encoded_sentence(game) -> None:
    encoded = MODULE.GAMES[game].encode(SENTENCES["fr"])
    assert _best_game(encoded) == game


def test_plain_text_is_not_a_language_game() -> None:
    assert _decode("Bonjour tout le monde, voici un texte normal en français.")["status"] == "error"


def test_encode_requires_a_game() -> None:
    result = LanguageGamesPlugin().execute({"text": "bonjour", "mode": "encode"})
    assert result["status"] == "error"
