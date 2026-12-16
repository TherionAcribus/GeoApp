from __future__ import annotations

import random
import string
from typing import Any, Dict

from plugins.testing import load_plugin_class

SubstitutionSolverPlugin = load_plugin_class(__file__)

ALPHABET = string.ascii_uppercase


def _encipher(plain: str, seed: int) -> tuple[str, str]:
    """Chiffre ``plain`` avec un alphabet aléatoire ; renvoie (chiffré, alphabet chiffré)."""
    letters = list(ALPHABET)
    random.Random(seed).shuffle(letters)
    cipher_alphabet = "".join(letters)
    table = str.maketrans(ALPHABET + ALPHABET.lower(), cipher_alphabet + cipher_alphabet.lower())
    return plain.translate(table), cipher_alphabet


def _run(**inputs: Any) -> Dict[str, Any]:
    return SubstitutionSolverPlugin().execute(inputs)


# ----------------------------------------------------------------------
# Résolution sans clé
# ----------------------------------------------------------------------
def test_solves_french_cryptogram_keeping_case_and_punctuation() -> None:
    plain = "Le tresor est cache sous la grosse pierre pres du pont."
    cipher, _ = _encipher(plain, 7)

    result = _run(text=cipher, mode="decode", seed=1)

    assert result["status"] == "ok"
    best = result["results"][0]
    assert best["text_output"] == plain
    assert best["metadata"]["language"] == "fr"
    assert len(result["results"]) > 1  # les alternatives sont proposées


def test_solves_english_cryptogram() -> None:
    plain = "LOOK FOR A SMALL MAGNETIC CONTAINER BEHIND THE INFORMATION BOARD NEAR THE CAR PARK"
    cipher, _ = _encipher(plain, 107)

    # Langue indiquée : en « auto », la recherche est bornée en temps et partage son
    # budget avec le français, ce qui rend le 1er rang non déterministe (~15/16).
    result = _run(text=cipher, seed=1, language="en")

    assert result["results"][0]["text_output"] == plain
    assert result["results"][0]["metadata"]["language"] == "en"


def test_solves_written_coordinates() -> None:
    plain = (
        "NORD QUARANTE HUIT DEGRES CINQUANTE ET UN VIRGULE DEUX CENT TROIS "
        "EST DEUX DEGRES VINGT VIRGULE CENT QUARANTE"
    )
    cipher, _ = _encipher(plain, 102)

    result = _run(text=cipher, seed=1)

    assert result["results"][0]["text_output"] == plain


def test_returned_key_decodes_the_text_again() -> None:
    plain = "CHERCHEZ SOUS LE BANC EN FACE DE LA FONTAINE DU VILLAGE"
    cipher, _ = _encipher(plain, 101)

    best = _run(text=cipher, seed=1)["results"][0]
    key = best["parameters"]["key"]

    assert sorted(key) == list(ALPHABET)
    replay = _run(text=cipher, mode="decode", key=key)
    assert replay["results"][0]["text_output"] == best["text_output"]


def test_known_mappings_are_kept() -> None:
    plain = "SOUS LE PONT DE PIERRE COULE LA RIVIERE ET NOS AMOURS"
    cipher, cipher_alphabet = _encipher(plain, 109)
    cipher_of = {letter: cipher_alphabet[i] for i, letter in enumerate(ALPHABET)}

    result = _run(text=cipher, known_mappings=f"{cipher_of['P']}=P, {cipher_of['V']}=V", seed=1)

    assert result["status"] == "ok"
    for candidate in result["results"]:
        mapping = candidate["metadata"]["mapping"].split()
        assert f"{cipher_of['P']}→P" in mapping
        assert f"{cipher_of['V']}→V" in mapping
    assert result["results"][0]["text_output"] == plain


def test_known_words_resolve_a_short_ambiguous_text() -> None:
    plain = "RENDEZ VOUS AU VIEUX MOULIN"
    cipher, _ = _encipher(plain, 7)

    result = _run(text=cipher, known_words="rendez, moulin", seed=1)

    best = result["results"][0]
    assert best["text_output"] == plain
    assert "Texte court" in " ".join(best["metadata"]["warnings"])


def test_known_words_need_word_boundaries() -> None:
    plain = "LESCOORDONNEESFINALESSONTCACHEESDANSLETEXTEDELACHANSON"
    cipher, _ = _encipher(plain, 110)

    result = _run(text=cipher, known_words="NORD", effort="rapide", seed=1)

    assert result["status"] == "ok"
    assert any("séparation des mots" in w for w in result["results"][0]["metadata"]["warnings"])


def test_solves_transcribed_symbols() -> None:
    plain = "LE TRESOR EST CACHE SOUS LA GROSSE PIERRE PRES DU PONT"
    numbers = random.Random(3).sample(range(10, 99), 26)
    symbols = " / ".join(" ".join(str(numbers[ord(ch) - 65]) for ch in word) for word in plain.split())

    result = _run(text=symbols, input_format="symbols", seed=1)

    best = result["results"][0]
    assert best["text_output"] == plain
    assert "key" not in best["parameters"]  # pas d'alphabet chiffré pour des symboles
    assert f"{numbers[ord('T') - 65]}→T" in best["metadata"]["mapping"].split()


def test_low_index_of_coincidence_is_flagged() -> None:
    # Un Vigenère aplatit les fréquences du clair : ce n'est pas une substitution simple.
    plain = (
        "FELICITATIONSVOUSAVEZRESOLULEPREMIERENIGMEDECETTESERIEILVOUSRESTEENCORE"
        "TROISETAPESAVANTLEFINALQUISETROUVEAUPIEDDUGRANDCHENE"
    )
    key = "GEOCACHINGXQZ"
    vigenere = "".join(
        ALPHABET[(ALPHABET.index(ch) + ALPHABET.index(key[i % len(key)])) % 26] for i, ch in enumerate(plain)
    )

    result = _run(text=vigenere, effort="rapide", seed=1)

    assert result["status"] == "ok"
    best = result["results"][0]
    assert any("coïncidence" in w for w in best["metadata"]["warnings"])
    assert best["confidence"] <= 0.5


# ----------------------------------------------------------------------
# Avec une clé
# ----------------------------------------------------------------------
def test_keyword_builds_the_cipher_alphabet_and_round_trips() -> None:
    encoded = _run(text="Rendez-vous au moulin", mode="encode", key="GEOCACHE")

    assert encoded["status"] == "ok"
    assert encoded["results"][0]["parameters"]["key"] == "GEOCAHBDFIJKLMNPQRSTUVWXYZ"
    assert encoded["results"][0]["text_output"] == "Ramcaz-vnus gu lnukfm"

    decoded = _run(text="Ramcaz-vnus gu lnukfm", mode="decode", key="GEOCACHE")
    assert decoded["results"][0]["text_output"] == "Rendez-vous au moulin"


def test_full_cipher_alphabet_is_used_as_is() -> None:
    alphabet = "QWERTYUIOPASDFGHJKLZXCVBNM"
    encoded = _run(text="GEOCACHE", mode="encode", key=alphabet)

    assert encoded["results"][0]["text_output"] == "UTGEQEIT"


# ----------------------------------------------------------------------
# Erreurs
# ----------------------------------------------------------------------
def test_too_short_text_is_refused() -> None:
    result = _run(text="ABC DEF")

    assert result["status"] == "error"
    assert "trop court" in result["summary"]


def test_more_than_26_symbols_is_refused() -> None:
    result = _run(text=" ".join(str(n) for n in range(30)), input_format="symbols")

    assert result["status"] == "error"
    assert "homophonique" in result["summary"]


def test_conflicting_mappings_are_refused() -> None:
    result = _run(text="ABCDEFGHIJKLMNOPQRSTUV", known_mappings="A=E, B=E")

    assert result["status"] == "error"
    assert "deux symboles" in result["summary"]


def test_encode_requires_a_key() -> None:
    result = _run(text="BONJOUR", mode="encode")

    assert result["status"] == "error"


def test_unknown_language_is_refused() -> None:
    result = _run(text="ABCDEFGHIJKLMNOPQRSTUV", language="xx")

    assert result["status"] == "error"
    assert "non disponible" in result["summary"]
