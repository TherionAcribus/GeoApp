"""Tests du plugin monome_dinome : exemple de l'ACA, découpage, cassage."""

from __future__ import annotations

from plugins.testing import load_plugin_class, load_plugin_module

MonomeDinomePlugin = load_plugin_class(__file__)
M = load_plugin_module(__file__)

ACA_CIPHER = "60067 60627 53932 51683 46553 44460 87951 68038 60579 5359"


def _run(**inputs):
    return MonomeDinomePlugin().execute(inputs)


def test_aca_grid_and_digits():
    assert M.box("NOTARIES", ("Y", "Z")) == "NOTARIESBCDFGHKLMPQUVWXY"
    assert M.digit_key("RMASTERTON") == [6, 3, 1, 8, 9, 2, 7, 0, 5, 4]
    assert M.digit_key("6318927054") == [6, 3, 1, 8, 9, 2, 7, 0, 5, 4]


def test_aca_example():
    result = _run(text="high frequency keys shorten ciphertext", mode="encode", keyword="NOTARIES", digits="RMASTERTON")
    assert result["results"][0]["text_output"] == ACA_CIPHER
    decoded = _run(text=ACA_CIPHER + ".", keyword="NOTARIES", digits="6318927054")
    assert decoded["results"][0]["text_output"] == "HIGHFREQUENCYKEYSSHORTENCIPHERTEXT"


def test_merged_letters():
    encoded = _run(text="JAZZ", mode="encode", keyword="NOTARIES", digits="6318927054")["results"][0]["text_output"]
    assert _run(text=encoded, keyword="NOTARIES", digits="6318927054")["results"][0]["text_output"] == "IAYY"


def test_bad_tokenization_is_refused():
    assert M.tokenize("6366", (6, 3)) is None
    assert M.tokenize("16", (6, 3)) is None


def test_invalid_digit_key():
    assert _run(text="123", keyword="NOTARIES", digits="12345")["status"] == "error"


def test_crack(monkeypatch):
    monkeypatch.setattr(M, "CRACK_BUDGET_SECONDS", 8.0)
    plain = ("The hidden cache is located under the old oak tree near the river bank, look for a small green box "
             "behind the large stones at the water's edge and sign the log")
    cipher = _run(text=plain, mode="encode", keyword="WINTERS", digits="4718290365")["results"][0]["text_output"]
    result = _run(text=cipher)
    assert result["results"][0]["parameters"]["row_digits"] == "47"
    assert result["results"][0]["text_output"].startswith("THEHIDDENCACHEISLOCATEDUNDERTHEOLDOAKTREE")
