from __future__ import annotations

import hashlib

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

HashBreakerPlugin = load_plugin_class(__file__)
MODULE = load_plugin_module(__file__)

FINAL = "N 48° 51.234 E 002° 21.456"
MD5 = hashlib.md5(FINAL.encode("utf-8")).hexdigest()


def _run(**inputs):
    return HashBreakerPlugin().execute(inputs)


def _found(**inputs) -> str:
    result = _run(**inputs)
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]["text_output"]


# ----------------------------------------------------------------------
# Syntaxe des valeurs (compatible GC Wizard, plus les zéros de tête)
# ----------------------------------------------------------------------
def test_value_syntax() -> None:
    assert MODULE.parse_values("0-3") == ["0", "1", "2", "3"]
    assert MODULE.parse_values("1,3,5") == ["1", "3", "5"]
    assert MODULE.parse_values("4-8#2") == ["4", "6", "8"]
    assert MODULE.parse_values("3-1") == ["1", "2", "3"]  # plage descendante, triée
    assert MODULE.parse_values("1-3, 2, 10") == ["1", "2", "3", "10"]  # sans doublon
    assert MODULE.parse_values("05-07") == ["05", "06", "07"]  # GC Wizard donnerait 5, 6, 7
    with pytest.raises(ValueError):
        MODULE.parse_values("a-z")


def test_variables_parsing() -> None:
    assert MODULE.parse_variables("A=0-1; b=5\nC : 7,8") == {"A": ["0", "1"], "B": ["5"], "C": ["7", "8"]}
    with pytest.raises(ValueError):
        MODULE.parse_variables("A=1; A=2")


def test_algorithm_detection_by_length() -> None:
    names = lambda h: [n for n, _ in MODULE.algorithms_for(bytes.fromhex(h), "auto")]  # noqa: E731
    assert names(MD5) == ["md5", "md4"]  # MD4 (Python pur) en dernier
    assert "sha1" in names(hashlib.sha1(b"x").hexdigest())
    assert {"sha256", "sha3_256", "blake2b256"} <= set(names(hashlib.sha256(b"x").hexdigest()))


# ----------------------------------------------------------------------
# Recherche par masque
# ----------------------------------------------------------------------
def test_mask_with_variables() -> None:
    assert _found(hash=MD5, mask="N 48° 51.ABC E 002° 21.DFG", variables="A=0-9;B=0-9;C=0-9;D=4;F=0-9;G=6") == FINAL


def test_mask_with_wildcards_and_repeated_variable() -> None:
    assert _found(hash=MD5, mask="N 48° 51.2?? E 002° 21.456") == FINAL
    # A apparaît deux fois : même valeur aux deux endroits.
    md5 = hashlib.md5(b"N 48 51.444 E 002 21.444").hexdigest()
    assert _found(hash=md5, mask="N 48 51.AAA E 002 21.AAA", variables="A=0-9") == "N 48 51.444 E 002 21.444"


def test_mask_expressions_are_evaluated() -> None:
    assert _found(hash=MD5, mask="N 48° 5[A-3].[B*2]34 E 002° 21.456", variables="A=0-9; B=0-9") == FINAL


@pytest.mark.parametrize("algorithm", ["sha1", "sha256", "sha512", "sha3_256", "ripemd160", "blake2b256"])
def test_other_algorithms(algorithm: str) -> None:
    digest = MODULE._ALGORITHM_FACTORIES[algorithm]()
    if digest is None:
        pytest.skip(f"{algorithm} indisponible dans cet OpenSSL")
    assert _found(hash=digest(FINAL.encode("utf-8")).hex(), mask="N 48° 51.23? E 002° 21.456") == FINAL


def test_case_and_encoding_options() -> None:
    upper = hashlib.md5(b"NORD QUARANTE HUIT").hexdigest()
    assert _found(hash=upper, mask="nord quarante hui?".replace("?", "t"), case="upper") == "NORD QUARANTE HUIT"
    latin1 = hashlib.md5(FINAL.encode("latin-1")).hexdigest()
    assert _run(hash=latin1, mask="N 48° 51.23? E 002° 21.456")["status"] == "error"  # ° en UTF-8 par défaut
    assert _found(hash=latin1, mask="N 48° 51.23? E 002° 21.456", encoding="both") == FINAL


def test_undeclared_letter_inside_a_number_is_reported() -> None:
    result = _run(hash=MD5, mask="N 48° 51.23? E 002° 2E.456")

    assert result["status"] == "error"
    assert "non déclarée" in result["summary"]


# ----------------------------------------------------------------------
# Recherche par zone
# ----------------------------------------------------------------------
def test_center_parsing() -> None:
    assert MODULE.parse_center("N 48° 51.234 E 002° 21.456") == (2931234, 141456)
    assert MODULE.parse_center("S 33 52.100, W 151 12.500") == (-2032100, -9072500)
    assert MODULE.parse_center("48.8539, 2.3576") == (round(48.8539 * 60000), round(2.3576 * 60000))


def test_zone_search_finds_coordinates_and_returns_them() -> None:
    result = _run(hash=MD5, search="zone", center="N 48° 51.300 E 002° 21.500", radius_m=200, zone_format="gc")

    assert result["status"] == "ok"
    best = result["results"][0]
    assert best["text_output"] == FINAL
    assert best["coordinates"]["raw"] == ["N 48° 51.234 E 002° 21.456"]
    assert best["coordinates"]["decimal"]["lat"] == pytest.approx(48 + 51.234 / 60, abs=1e-6)


def test_zone_search_other_writing() -> None:
    sha1 = hashlib.sha1(b"N4851234E00221456").hexdigest()
    assert _found(hash=sha1, search="zone", center="48.855, 2.358", radius_m=300) == "N4851234E00221456"


def test_zone_outside_radius_is_not_found() -> None:
    result = _run(hash=MD5, search="zone", center="N 48° 52.000 E 002° 21.456", radius_m=100, zone_format="gc")

    assert result["status"] == "error"
    assert "Aucune correspondance" in result["summary"]


# ----------------------------------------------------------------------
# Garde-fous
# ----------------------------------------------------------------------
def test_errors_and_limits() -> None:
    assert _run(hash="zz", mask="N ?")["status"] == "error"  # pas de l'hexadécimal
    assert _run(hash=MD5, mask="")["status"] == "error"
    assert _run(hash=MD5, mask="?", algorithm="sha1")["status"] == "error"  # longueur incompatible
    assert "trop" in _run(hash=MD5, mask="?" * 12)["summary"]  # 10^12 combinaisons
    assert _run(hash=MD5, mask="[A+__import__('os')]", variables="A=1")["status"] == "error"


def test_time_limit_reports_an_incomplete_search() -> None:
    result = _run(hash=MD5, mask="N 48° 51.??? E 002° 2?.???", max_seconds=1)

    assert result["status"] == "error"
    assert "interrompue" in result["summary"]


# ----------------------------------------------------------------------
# Algorithmes ajoutés : CRC32, Adler-32, BLAKE2s, et en Python pur MD4,
# Keccak d'origine, Whirlpool (vecteurs publiés : RFC 1320, Ethereum,
# NESSIE/ISO, Wikipédia)
# ----------------------------------------------------------------------
EXTRA = load_plugin_module(__file__, "extra_hashes.py")
FOX = b"The quick brown fox jumps over the lazy dog"


def test_md4_rfc1320_vectors() -> None:
    assert EXTRA.md4(b"").hex() == "31d6cfe0d16ae931b73c59d7e0c089c0"
    assert EXTRA.md4(b"abc").hex() == "a448017aaf21d8525fc10ae87aa6729d"
    assert EXTRA.md4(b"message digest").hex() == "d9130a8164549fe818874806e1c7014b"
    assert EXTRA.md4(b"abcdefghijklmnopqrstuvwxyz").hex() == "d79e1c308aa5bbcdeea8ed63df412da9"


def test_keccak_matches_sha3_with_fips_padding_and_ethereum_vectors() -> None:
    for size in (28, 32, 48, 64):
        for message in (b"", b"abc", FOX, b"x" * 135, b"x" * 136, b"x" * 300):
            assert EXTRA.keccak(message, size, 0x06) == hashlib.new(f"sha3_{size * 8}", message).digest()
    assert EXTRA.keccak(b"", 32).hex() == "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"
    assert EXTRA.keccak(b"abc", 32).hex() == "4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45"


def test_whirlpool_vectors() -> None:
    assert EXTRA.whirlpool(b"").hex().upper() == (
        "19FA61D75522A4669B44E39C1D2E1726C530232130D407F89AFEE0964997F7A7"
        "3E83BE698B288FEBCF88E3E03C4F0757EA8964E59B63D93708B138CC42A66EB3"
    )
    assert EXTRA.whirlpool(b"abc").hex().upper() == (
        "4E2448A4C6F486BB16B6562C73B4020BF3043E3A731BCE721AE1B303D97E6D4C"
        "7181EEBDB6C57E277D0E34957114CBD6C797FC9D95D8B582D225292076D4EEF5"
    )
    assert EXTRA.whirlpool(FOX).hex().upper() == (
        "B97DE512E91E3828B40D2B0FDCE9CEB3C4A71F9BEA8D88E75C4FA854DF36725F"
        "D2B52EB6544EDCACD6F8BEDDFEA403CB55AE31F03AD62A5EF54E42EE82C3FB35"
    )


def test_checksums_are_found_by_length() -> None:
    crc = f"{0x414FA339:08x}"  # CRC32 du renard (Wikipédia)
    assert MODULE._ALGORITHM_FACTORIES["crc32"]()(FOX).hex() == crc
    assert MODULE._ALGORITHM_FACTORIES["adler32"]()(b"Wikipedia").hex() == "11e60398"
    assert {"crc32", "adler32"} == {n for n, _ in MODULE.algorithms_for(bytes.fromhex(crc), "auto")}


@pytest.mark.parametrize("algorithm, function", [
    ("md4", lambda data: EXTRA.md4(data)),
    ("keccak256", lambda data: EXTRA.keccak(data, 32)),
    ("whirlpool", lambda data: EXTRA.whirlpool(data)),
    ("blake2s256", lambda data: hashlib.blake2s(data).digest()),
    ("crc32", lambda data: __import__("zlib").crc32(data).to_bytes(4, "big")),
])
def test_auto_search_finds_new_algorithms(algorithm, function) -> None:
    target = function(FINAL.encode("utf-8")).hex()
    result = _run(hash=target, mask="N 48° 51.2AB E 002° 21.456", variables="A=0-9;B=0-9")
    assert result["status"] == "ok", result["summary"]
    assert result["results"][0]["text_output"] == FINAL
    assert result["results"][0]["parameters"]["algorithm"] == algorithm


def test_slow_algorithms_run_only_after_fast_ones() -> None:
    target = EXTRA.md4(FINAL.encode("utf-8")).hex()
    result = _run(hash=target, mask="N 48° 51.2AB E 002° 21.456", variables="A=0-9;B=0-9")
    metadata = result["results"][0]["metadata"]
    assert metadata["slow_pass"]["algorithms"] == ["md4"]
    # une empreinte MD5 trouvée ne déclenche pas le passage lent
    found = _run(hash=MD5, mask="N 48° 51.2AB E 002° 21.456", variables="A=0-9;B=0-9")
    assert "slow_pass" not in found["results"][0]["metadata"]


def test_short_digest_warns_about_collisions() -> None:
    target = __import__("zlib").crc32(FINAL.encode("utf-8")).to_bytes(4, "big").hex()
    result = _run(hash=target, mask="N 48° 51.2AB E 002° 21.456", variables="A=0-9;B=0-9", algorithm="crc32")
    assert "32 bits" in result["summary"]
