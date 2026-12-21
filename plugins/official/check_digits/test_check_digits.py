"""Tests du plugin check_digits : vecteurs de référence, clés attendues, complétions."""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

CheckDigitsPlugin = load_plugin_class(__file__)
A = load_plugin_module(__file__, "algorithms.py")

# Numéros valides publiés (Wikipédia, spécimen ICAO 9303, exemples des normes).
VECTORS = [
    ("luhn", "79927398713"),
    ("luhn", "490154203237518"),  # IMEI
    ("ean", "4006381333931"),
    ("ean", "036000291452"),  # UPC-A
    ("ean", "96385074"),  # EAN-8
    ("ean", "9780306406157"),  # ISBN-13
    ("upce", "01234565"),
    ("isbn10", "0306406152"),
    ("isbn10", "080442957X"),
    ("issn", "03178471"),
    ("issn", "03785955"),
    ("iban", "GB82WEST12345698765432"),
    ("iban", "FR1420041010050500013M02606"),
    ("isin", "US0378331005"),
    ("vin", "1M8GDM9AXKP042788"),
    ("verhoeff", "2363"),
    ("damm", "5724"),
    ("mrz", "L898902C<3"),  # spécimen ICAO : numéro de document
    ("mrz", "6908061"),  # date de naissance
    ("mrz", "9406236"),  # date d'expiration
    ("rib", "20041010050500013M02606"),
    ("steuer_id", "86095742719"),
    ("upu_s10", "RA473124829GB"),
]


def _run(text: str, **inputs):
    return CheckDigitsPlugin().execute({"text": text, **inputs})


def _first(text: str, **inputs) -> dict:
    result = _run(text, **inputs)
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]


@pytest.mark.parametrize("system, number", VECTORS)
def test_reference_vectors_are_valid(system, number):
    assert A.SYSTEMS[system].valid(number)
    item = _first(number, system=system)
    assert item["metadata"]["valid"] is True


@pytest.mark.parametrize("system, number", VECTORS)
def test_compute_round_trip(system, number):
    s = A.SYSTEMS[system]
    a, b = s.span(len(number))
    body = number[:a] + number[b:]
    item = _first(body, mode="encode", system=system)
    assert item["text_output"] == number


@pytest.mark.parametrize("system, number", VECTORS)
def test_unknown_check_is_completed(system, number):
    s = A.SYSTEMS[system]
    a, b = s.span(len(number))
    item = _first(number[:a] + "?" * (b - a) + number[b:], system=system)
    assert number in item["metadata"]["completions"]


def test_wrong_check_gives_expected_one():
    item = _first("4006381333932", system="ean")
    assert item["metadata"]["valid"] is False
    assert item["metadata"]["expected_check"] == "1"
    assert item["text_output"] == "4006381333931"


def test_iban_wrong_key_is_corrected_in_place():
    item = _first("FR1520041010050500013M02606", system="iban")
    assert item["text_output"] == "FR1420041010050500013M02606"
    assert item["metadata"]["expected_check"] == "14"


def test_auto_detection_prefers_specific_systems():
    assert _first("978-0-306-40615-7")["metadata"]["system"] == "ean"
    assert _first("0-306-40615-2")["metadata"]["system"] == "isbn10"
    assert _first("FR14 2004 1010 0505 0001 3M02 606")["metadata"]["system"] == "iban"
    assert _first("1M8GDM9AXKP042788")["metadata"]["system"] == "vin"
    assert _first("RA473124829GB")["metadata"]["system"] == "upu_s10"


def test_auto_keeps_luhn_for_imei_and_cards():
    result = _run("490154203237518")
    assert result["results"][0]["metadata"]["system"] == "luhn"
    assert "IMEI" in result["results"][0]["metadata"]["description"]


def test_auto_hides_generic_noise_when_a_specific_system_matches():
    result = _run("978-0-306-40615-?")
    systems = {r["metadata"]["system"] for r in result["results"]}
    assert systems == {"ean"}
    assert result["results"][0]["text_output"] == "9780306406157"


def test_unknown_digit_inside_number():
    item = _first("4?06381333931", system="ean")
    assert item["metadata"]["completions"] == ["4006381333931"]


def test_several_unknowns_list_all_completions():
    item = _first("40063813339??", system="ean")
    completions = item["metadata"]["completions"]
    assert item["metadata"]["completion_count"] == 10
    assert "4006381333931" in completions
    assert all(A.SYSTEMS["ean"].valid(c) for c in completions)


def test_isbn10_completion_can_end_with_x():
    assert _first("080442957?", system="isbn10")["text_output"] == "080442957X"


def test_too_many_unknowns_is_refused():
    result = _run("1??????", system="luhn")
    assert result["status"] == "error"
    assert "combinaisons" in result["summary"]


def test_steuer_id_shape():
    assert A.steuer_id_shape("86095742719")
    assert not A.steuer_id_shape("79927398713")  # deux chiffres répétés
    assert not A.steuer_id_shape("06095742719")  # zéro en tête


def test_nir_with_corsica():
    s = A.SYSTEMS["nir"]
    body = "185032A001234"  # homme, né en mars 1985 en Corse-du-Sud (2A)
    number = s.with_check(body, A.nir_compute(body))
    assert s.valid(number)
    assert A.nir_compute(body) == f"{97 - int(body.replace('2A', '19')) % 97:02d}"


def test_upce_expansion():
    assert A.upce_to_upca("01234565") == "012345000065"
    assert A.upce_to_upca("04252614") == "042100005264"


def test_pzn_without_possible_key():
    # 1×1 + 2×2 + … : reste 10 pour ce numéro, la PZN n'existe pas
    body = next(f"{n:07d}" for n in range(10**6, 10**7) if sum(int(d) * w for d, w in zip(f"{n:07d}", range(1, 8))) % 11 == 10)
    result = _run(body, mode="encode", system="pzn")
    assert result["status"] == "error"


def test_several_lines():
    result = _run("490154203237518\n0306406152")
    systems = {r["metadata"]["system"] for r in result["results"]}
    assert {"luhn", "isbn10"} <= systems


def test_digit_sums():
    assert A.digit_sums("79927398713") == {"digit_sum": 65, "digital_root": 2, "alternating_sum": 19}
    assert _first("79927398713", system="luhn")["metadata"]["digit_sums"]["digit_sum"] == 65


def test_non_number_is_an_error():
    assert _run("HELLO WORLD")["status"] == "error"
    assert _run("")["status"] == "error"
