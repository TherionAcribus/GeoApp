from __future__ import annotations

from typing import Any, Dict, List

from plugins.testing import load_plugin_class

JulianDayPlugin = load_plugin_class(__file__)


def _run(**inputs: Any) -> Dict[str, Any]:
    return JulianDayPlugin().execute(inputs)


def _by_kind(**inputs: Any) -> Dict[str, Dict[str, Any]]:
    result = _run(**inputs)
    assert result["status"] == "ok", result
    return {r["metadata"]["kind"]: r for r in result["results"]}


def _jd(text: str, **inputs: Any) -> str:
    return _by_kind(text=text, mode="to_jd", **inputs)["jd"]["text_output"]


def _date(text: str, **inputs: Any) -> str:
    return _run(text=text, mode="to_date", **inputs)["results"][0]["text_output"]


def _readings(text: str) -> List[str]:
    """Lectures d'un nombre, dans l'ordre (sans les conversions de la meilleure lecture)."""
    return [r["metadata"]["kind"] for r in _run(text=text)["results"] if r["metadata"]["kind"] in {"jd", "mjd", "ordinal", "excel", "excel1904"}]


def _gregorian(text: str, **inputs: Any) -> str:
    return _by_kind(text=text, mode="to_jd", **inputs)["date"]["text_output"]


# ----------------------------------------------------------------------
# Références (Meeus, Astronomical Algorithms, chap. 7 ; USNO)
# ----------------------------------------------------------------------
def test_j2000() -> None:
    kinds = _by_kind(text="1er janvier 2000 12:00", mode="to_jd")

    assert kinds["jd"]["text_output"] == "2451545.0"
    assert kinds["jdn"]["text_output"] == "2451545"
    assert kinds["mjd"]["text_output"] == "51544.5"
    assert kinds["jd"]["metadata"]["weekday"] == "samedi"


def test_meeus_examples_date_to_jd() -> None:
    assert _jd("1957-10-04 19:26:24") == "2436116.31"  # 4,81 octobre 1957
    assert _jd("27/01/333 12:00") == "1842713.0"  # calendrier julien
    assert _jd("1er janvier 4713 av. J.-C. 12:00") == "0.0"
    assert _jd("-4712-01-01 12:00") == "0.0"


def test_meeus_examples_jd_to_date() -> None:
    assert _date("2436116.31", number_type="jd") == "1957-10-04 19:26:24 UT"
    assert _date("1842713.0", number_type="jd") == "0333-01-27 12:00:00 UT"
    assert _date("1507900.13", number_type="jd") == "-0584-05-28 15:07:12 UT"  # 0,63 jour


def test_gregorian_reform() -> None:
    assert _by_kind(text="4/10/1582", mode="to_jd")["jdn"]["text_output"] == "2299160"
    assert _by_kind(text="15/10/1582", mode="to_jd")["jdn"]["text_output"] == "2299161"
    gap = _run(text="10/10/1582", mode="to_jd")
    assert gap["status"] == "error" and "n'existent pas" in gap["summary"]
    # Forcé en grégorien proleptique, le 10 octobre 1582 existe.
    assert _by_kind(text="10/10/1582", mode="to_jd", calendar="gregorian")["jdn"]["text_output"] == "2299156"


def test_without_time_the_day_number_comes_first() -> None:
    result = _run(text="14 juillet 1789")
    outputs = [r["text_output"] for r in result["results"]]

    assert outputs[:3] == ["2374674", "2374673.5", "-25327.0"]
    assert result["results"][4]["text_output"] == "1789-07-03"  # calendrier julien
    assert result["results"][0]["metadata"]["weekday"] == "mardi"


def test_ordinal_date() -> None:
    kinds = _by_kind(text="2024-05-02", mode="to_jd")

    assert kinds["ordinal"]["text_output"] == "24123"
    assert kinds["ordinal"]["metadata"]["day_of_year"] == 123
    assert _date("24123", number_type="ordinal") == "2024-05-02"
    assert _date("2024366", number_type="ordinal") == "2024-12-31"
    assert _run(text="23366", mode="to_date", number_type="ordinal")["status"] == "error"


def test_mjd() -> None:
    assert _date("0", number_type="mjd") == "1858-11-17"
    assert _date("MJD 60000") == "2023-02-25"
    assert _date("JJM 51544,5") == "2000-01-01 12:00:00 UT"


def test_auto_ranks_the_plausible_readings() -> None:
    modern_jd = _run(text="2460000.5")["results"]
    assert modern_jd[0]["metadata"]["kind"] == "jd"
    assert modern_jd[0]["text_output"] == "2023-02-25"

    five_digits = _readings("24123")
    assert five_digits[:3] == ["ordinal", "excel", "mjd"]

    seven_digits = _readings("2024123")
    assert seven_digits[:2] == ["ordinal", "jd"]


def test_roundtrip_over_the_centuries() -> None:
    for text in ("29/02/1600", "29/02/1500", "31/12/1999 23:59:59", "1 mars 101 av. J.-C.", "15/08/9999"):
        jd = _jd(text)
        date = _date(jd, number_type="jd")
        kinds = _by_kind(text=date.replace(" UT", ""), mode="to_jd")
        assert kinds["jd"]["text_output"] == jd, (text, jd, date)


def test_invalid_dates_and_inputs() -> None:
    assert _run(text="")["status"] == "error"
    assert _run(text="29/02/1900", mode="to_jd")["status"] == "error"  # pas bissextile en grégorien
    assert _run(text="29/02/1500", mode="to_jd")["status"] == "ok"  # bissextile en julien
    assert _run(text="32/01/2000", mode="to_jd")["status"] == "error"
    assert _run(text="-5", mode="to_date", number_type="jd")["status"] == "error"
    assert _run(text="abc", mode="to_date")["status"] == "error"
    assert _run(text="2000-01-01", calendar="maya")["status"] == "error"


# ----------------------------------------------------------------------
# Autres calendriers
# ----------------------------------------------------------------------
def test_dates_from_other_calendars() -> None:
    assert _gregorian("15 Nissan 5784") == "2024-04-23"  # Pessah
    assert _gregorian("14 Adar II 5784") == "2024-03-24"  # Pourim d'une année embolismique
    assert _gregorian("1 Tichri 5785") == "2024-10-03"  # Roch Hachana
    assert _gregorian("1 Ramadan 1445") == "2024-03-11"
    assert _gregorian("10 dhou al-hijja 1445") == "2024-06-17"
    assert _gregorian("1 Farvardin 1403") == "2024-03-20"  # Norouz
    assert _gregorian("29 Koiak 1741") == "2025-01-07"  # Noël copte
    assert _gregorian("1 Meskerem 2017") == "2024-09-11"  # Nouvel An éthiopien
    assert _gregorian("18 brumaire an VIII") == "1799-11-09"
    assert _gregorian("9 thermidor an II") == "1794-07-27"
    assert _gregorian("jour de la Vertu an II") == "1794-09-17"
    assert _gregorian("13.0.0.0.0") == "2012-12-21"


def test_tir_is_persian_or_ethiopian_by_year() -> None:
    assert _gregorian("1 Tir 1403") == "2024-06-21"
    assert _gregorian("1 Tir 2017") == "2025-01-09"
    assert _gregorian("1 Tir 1403", source_calendar="ethiopian") == "1410-12-27"  # avant 1582 : date civile julienne


def test_numeric_date_in_a_chosen_calendar() -> None:
    assert _gregorian("01/09/1445", source_calendar="islamic") == "2024-03-11"
    assert _run(text="15/01/5784", mode="to_jd", source_calendar="hebrew")["status"] == "error"


def test_a_date_is_shown_in_every_calendar() -> None:
    kinds = _by_kind(text="21/12/2012", mode="to_jd")

    assert kinds["maya"]["text_output"] == "13.0.0.0.0 (4 Ajaw, 3 K'ank'in)"
    assert kinds["republican"]["text_output"] == "1er nivôse an CCXXI"
    assert kinds["republican"]["metadata"]["details"]["decade_day"] == "primidi"
    assert kinds["hebrew"]["text_output"] == "8 Tevet 5773"
    assert kinds["islamic"]["text_output"] == "7 Safar 1434"  # arithmétique (8 selon l'observation saoudienne)
    assert kinds["persian"]["text_output"] == "1 Dey 1391"
    assert kinds["coptic"]["text_output"] == "12 Koiak 1729"
    assert kinds["ethiopian"]["text_output"] == "12 Tahsas 2005"


def test_hebrew_new_year_day() -> None:
    # Le jour même de Roch Hachana, l'estimation de l'année tombe un an trop bas.
    assert _by_kind(text="16/09/2023", mode="to_jd")["hebrew"]["text_output"] == "1 Tichri 5784"
    assert _by_kind(text="15/09/2023", mode="to_jd")["hebrew"]["text_output"] == "29 Eloul 5783"


def test_calendars_absent_before_their_epoch() -> None:
    kinds = _by_kind(text="14 juillet 1789", mode="to_jd")

    assert "republican" not in kinds
    assert {"hebrew", "islamic", "persian", "coptic", "ethiopian", "maya"} <= set(kinds)


def test_every_calendar_text_reads_back() -> None:
    for kind, result in _by_kind(text="2024-09-16", mode="to_jd").items():
        if kind in {"hebrew", "islamic", "persian", "zoroastrian", "coptic", "ethiopian", "republican", "maya", "potrzebie"}:
            assert _gregorian(result["text_output"], source_calendar=kind) == "2024-09-16", kind


def test_number_reading_is_expanded_in_every_calendar() -> None:
    results = _run(text="2456283")["results"]

    assert results[0]["text_output"] == "2012-12-21 12:00:00 UT"
    assert any(r["text_output"].startswith("13.0.0.0.0") for r in results)


def test_invalid_dates_in_other_calendars() -> None:
    assert _run(text="14 Adar II 5785", mode="to_jd")["status"] == "error"  # 5785 n'a qu'un Adar
    assert _run(text="31 Mehr 1403", mode="to_jd")["status"] == "error"  # mois de 30 jours
    assert _run(text="6 Nasie 1741", mode="to_jd")["status"] == "error"  # 1741 : 5 jours épagomènes
    assert _run(text="13.20.0.0.0", mode="to_jd")["status"] == "error"
    assert _run(text="11 Tales 5 C.M.", mode="to_jd")["status"] == "error"  # mingos de 10 jours


# ----------------------------------------------------------------------
# Excel, zoroastrien (Yazdegard), Potrzebie
# ----------------------------------------------------------------------
def test_excel_serial_numbers() -> None:
    assert _by_kind(text="01/01/2000", mode="to_jd")["excel"]["text_output"] == "36526"
    assert _by_kind(text="01/01/2024", mode="to_jd")["excel"]["text_output"] == "45292"
    assert _by_kind(text="01/01/2000 12:00", mode="to_jd")["excel"]["text_output"] == "36526.5"
    assert "35064" in _by_kind(text="01/01/2000", mode="to_jd")["excel"]["metadata"]["note"]  # système 1904
    # Bogue de Lotus 1-2-3 : le n° 60 est un 29 février 1900 fictif.
    assert _by_kind(text="28/02/1900", mode="to_jd")["excel"]["text_output"] == "59"
    assert _by_kind(text="01/03/1900", mode="to_jd")["excel"]["text_output"] == "61"
    assert "excel" not in _by_kind(text="31/12/1899", mode="to_jd")


def test_excel_serial_to_date() -> None:
    assert _date("45292", number_type="excel") == "2024-01-01"
    assert _date("36526.75", number_type="excel") == "2000-01-01 18:00:00 UT"
    assert _date("59", number_type="excel") == "1900-02-28"
    assert _date("61", number_type="excel") == "1900-03-01"
    assert _date("35064", number_type="excel1904") == "2000-01-01"
    fictitious = _run(text="60", mode="to_date", number_type="excel")
    assert fictitious["status"] == "error" and "29 février 1900" in fictitious["summary"]


def test_zoroastrian_yazdegerd_era() -> None:
    assert _by_kind(text="1 Farvardin 1 Y.Z.", mode="to_jd")["jdn"]["text_output"] == "1952063"  # 16 juin 632
    assert _gregorian("1 Farvardin 1370 Y.Z.") == "2000-07-22"  # Norouz Qadimi (Wikipédia)
    assert _by_kind(text="22/07/2000", mode="to_jd")["zoroastrian"]["text_output"] == "1 Farvardin 1370 Y.Z."
    # Jusqu'en 375 Y.Z., les cinq jours gathas suivent le mois d'Aban ; ensuite, la fin de l'année.
    assert _gregorian("1 Azar 375 Y.Z.", calendar="julian") == "1006-11-15"
    assert _gregorian("Ahunavad 375 Y.Z.", calendar="julian") == "1006-11-10"
    assert _gregorian("Vahishtoisht 1393 Y.Z.") == "2024-07-15"
    assert _gregorian("1 Farvardin 1394 Y.Z.") == "2024-07-16"  # 1370 + 24 ans de 365 jours
    # Sans « Y.Z. », Farvardin reste le mois persan.
    assert _gregorian("1 Farvardin 1394") == "2015-03-21"


def test_potrzebie() -> None:
    assert _by_kind(text="01/10/1952", mode="to_jd")["potrzebie"]["text_output"] == "Tales 1, 0 C.M."
    assert _by_kind(text="30/09/1952", mode="to_jd")["potrzebie"]["text_output"] == "Tales 2, 0 B.M."
    assert _gregorian("Calculated 7, 201 C.M.") == "2007-10-29"
    assert _gregorian("7 Cal 201 C.M.") == "2007-10-29"
    assert _gregorian("Tales 2, 0 B.M.") == "1952-09-30"
    assert _run(text="Tales 1, 0 B.M.", mode="to_jd")["status"] == "error"
