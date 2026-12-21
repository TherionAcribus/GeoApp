"""Tests du plugin gromark_cipher : exemple de l'ACA, alphabet, clé courante, cassage."""

from __future__ import annotations

from plugins.testing import load_plugin_class, load_plugin_module

GromarkCipherPlugin = load_plugin_class(__file__)
M = load_plugin_module(__file__)

ACA_CIPHER = "23452 NFYCK BTIJC NWZYC ACJNA YNLQP WWSTW PJQFL 6"


def _run(**inputs):
    return GromarkCipherPlugin().execute(inputs)


def test_aca_alphabet_and_key():
    assert M.gromark_alphabet("ENIGMA") == "AJRXEBKSYGFPVIDOUMHQWNCLTZ"
    assert "".join(map(str, M.running_key([2, 3, 4, 5, 2], 35))) == "23452579772664982037023072537978066"


def test_repeated_letters_keyword():
    """REPEATED -> REPATD (la fiche ACA répète D et oublie G dans son bloc : coquille)."""
    assert M.gromark_alphabet("REPEATED") == "AGMVDIOXECKSZPFLURBJQYTHNW"


def test_aca_example():
    result = _run(text="there are up to ten substitutes per letter", mode="encode", keyword="ENIGMA", primer="23452")
    assert result["results"][0]["text_output"] == ACA_CIPHER
    decoded = _run(text=ACA_CIPHER + ".", keyword="ENIGMA")
    assert decoded["results"][0]["text_output"] == "THEREAREUPTOTENSUBSTITUTESPERLETTER"
    assert decoded["results"][0]["metadata"]["check_digit_ok"] is True


def test_wrong_check_digit_is_reported():
    decoded = _run(text=ACA_CIPHER[:-1] + "7", keyword="ENIGMA")
    assert decoded["results"][0]["metadata"]["check_digit_ok"] is False


def test_primer_is_required():
    assert _run(text="NFYCK BTIJC", keyword="ENIGMA")["status"] == "error"


def test_crack(monkeypatch):
    monkeypatch.setattr(M, "CRACK_BUDGET_SECONDS", 6.0)
    plain = ("The hidden cache is located under the old oak tree near the river bank, look for a small green box "
             "behind the large stones at the water's edge and sign the log")
    cipher = _run(text=plain, mode="encode", keyword="WINTERS", primer="81726")["results"][0]["text_output"]
    result = _run(text=cipher)
    assert result["results"][0]["text_output"] == M.S.letters_only(plain)
    assert result["results"][0]["parameters"]["primer"] == "81726"
