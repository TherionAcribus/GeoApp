from __future__ import annotations
from plugins.testing import load_plugin_class



VigenereCipherPlugin = load_plugin_class(__file__)


def plugin():
    return VigenereCipherPlugin()


# ---------------------------------------------------------------------------
# Encode tests
# ---------------------------------------------------------------------------

def test_encode_hello_with_key():
    result = plugin().execute({"text": "HELLO", "mode": "encode", "key": "KEY"})
    assert result["status"] == "success"
    assert result["results"][0]["text_output"] == "RIJVS"


# ---------------------------------------------------------------------------
# Decode tests
# ---------------------------------------------------------------------------

def test_decode_with_key():
    result = plugin().execute({"text": "RIJVS", "mode": "decode", "key": "KEY"})
    assert result["status"] == "success"
    assert result["results"][0]["text_output"] == "HELLO"


def test_encode_decode_roundtrip():
    p = plugin()
    encoded = p.execute({"text": "GEOCACHING", "mode": "encode", "key": "SECRET"})["results"][0]["text_output"]
    decoded = p.execute({"text": encoded, "mode": "decode", "key": "SECRET"})["results"][0]["text_output"]
    assert decoded == "GEOCACHING"


# ---------------------------------------------------------------------------
# Bruteforce tests
# ---------------------------------------------------------------------------

def test_bruteforce_with_candidate_keys():
    result = plugin().execute(
        {"text": "RIJVS", "mode": "bruteforce", "candidate_keys": ["KEY", "ABC", "XYZ"]}
    )
    assert result["status"] == "success"
    assert result["summary"]["total_results"] == 3
    # The correct key should produce HELLO
    outputs = [r["text_output"] for r in result["results"]]
    assert "HELLO" in outputs


def test_bruteforce_no_candidate_keys_returns_error():
    result = plugin().execute({"text": "RIJVS", "mode": "bruteforce"})
    assert result["status"] == "error"


# ---------------------------------------------------------------------------
# Error / edge cases
# ---------------------------------------------------------------------------

def test_empty_text_returns_error():
    result = plugin().execute({"text": "", "mode": "encode", "key": "KEY"})
    assert result["status"] == "error"


# ---------------------------------------------------------------------------
# Cassage sans clé
# ---------------------------------------------------------------------------

def _encipher(plain: str, key: str) -> str:
    return plugin().encode(plain, key)


def test_decode_without_key_cracks_a_french_text():
    plain = "ATTENTION AUX ORTIES ET AUX MOLDUS QUI SE PROMENENT AVEC LEURS CHIENS LE DIMANCHE MATIN"
    result = plugin().execute({"text": _encipher(plain, "MYSTERIEUX"), "mode": "decode", "seed": 1})

    assert result["status"] == "success"
    best = result["results"][0]
    assert best["text_output"] == plain
    assert best["parameters"]["key"] == "MYSTERIEUX"
    assert best["metadata"]["language"] == "fr"
    assert result["summary"]["message"].startswith("Clé la plus probable : MYSTERIEUX")


def test_crack_keeps_case_and_punctuation_and_reduces_repeated_keys():
    plain = "The final is located north fifty one degrees thirty point one two five, west zero degrees seven point four."
    result = plugin().execute({"text": _encipher(plain, "CLECLE"), "mode": "crack", "seed": 1})

    best = result["results"][0]
    assert best["text_output"] == plain
    assert best["parameters"]["key"] == "CLE"  # période minimale
    assert best["metadata"]["language"] == "en"


def test_crack_without_spaces():
    plain = "LESCOORDONNEESFINALESSONTCACHEESDANSLETEXTEDELACHANSONDUPETITPRINCE"
    result = plugin().execute({"text": _encipher(plain, "SECRET"), "mode": "decode", "seed": 1})

    assert result["results"][0]["text_output"] == plain
    assert result["results"][0]["metadata"]["word_boundaries"] is False


def test_dictionary_finds_a_key_too_long_for_statistics():
    # 20 lettres : la statistique s'arrête aux clés de 6 lettres, le dictionnaire va au-delà.
    plain = "THE KEY IS UNDER THE ROCK"
    result = plugin().execute({"text": _encipher(plain, "TREASURE"), "mode": "decode", "seed": 1})

    best = result["results"][0]
    assert best["text_output"] == plain
    assert best["metadata"]["method"] == "dictionnaire"
    assert best["metadata"]["max_key_length"] == 6


def test_detect_without_key_returns_only_the_best_crack():
    plain = "CHERCHEZ SOUS LE BANC EN FACE DE LA FONTAINE DU VILLAGE"
    result = plugin().execute({"text": _encipher(plain, "GEOCACHE"), "mode": "detect", "seed": 1})

    assert len(result["results"]) == 1
    assert result["results"][0]["text_output"] == plain


def test_crack_refuses_too_short_text():
    result = plugin().execute({"text": "RIJVS", "mode": "decode"})

    assert result["status"] == "error"
    assert "trop court" in result["summary"]["message"]


def test_crack_rejects_unknown_language():
    result = plugin().execute({"text": "RIJVS RIJVS RIJVS", "mode": "crack", "language": "xx"})

    assert result["status"] == "error"


def test_key_length_estimates_skip_multiples():
    module_plugin = plugin()
    plain = (
        "FELICITATIONS VOUS AVEZ RESOLU LE PREMIER ENIGME DE CETTE SERIE IL VOUS RESTE ENCORE TROIS ETAPES "
        "AVANT LE FINAL QUI SE TROUVE AU PIED DU GRAND CHENE PRES DE LA RIVIERE"
    )
    report = module_plugin.crack(
        _encipher(plain, "SECRET"), languages=["fr"], max_key_length=20, use_dictionary=False, seed=1, budget=1.0
    )
    estimates = report.info["key_length_estimates"]
    assert estimates[0] == 6
    assert 12 not in estimates and 18 not in estimates
