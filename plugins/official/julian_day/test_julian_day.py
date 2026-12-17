from __future__ import annotations

from typing import Any, Dict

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

    five_digits = [r["metadata"]["kind"] for r in _run(text="24123")["results"]]
    assert five_digits[:2] == ["ordinal", "mjd"]

    seven_digits = [r["metadata"]["kind"] for r in _run(text="2024123")["results"]]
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
