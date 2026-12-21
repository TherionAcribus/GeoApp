"""Tests du plugin modern_cipher : vecteurs normatifs, chiffrés produits par OpenSSL 3.5, allers-retours."""

from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

ModernCipherPlugin = load_plugin_class(__file__)
M = load_plugin_module(__file__)

PLAIN = "Rendez-vous au vieux moulin a 14h"

# Produits avec « openssl enc » (OpenSSL 3.5.6) à partir de PLAIN.
OPENSSL_VECTORS = [
    # -aes-256-cbc -md md5 -pass pass:geocache (format CryptoJS)
    ("U2FsdGVkX18GrDd8QC7NSsyPQIuVvRAu9G8xHQ6GBCzXitZDLVwm7nzLCnNXKzPXhCcWnhyBnBKmwNT9tvtwfQ==", "geocache", {}, "AES-256 CBC"),
    # -aes-128-cbc -md md5
    ("U2FsdGVkX1+swuqSJZboPOoNNBjp+kByVRMsqY+dil8Fd0cZy6VMcA0GT1A+wIwoZ7xm/cHN4mk94WJ03DM/vQ==", "geocache", {}, "AES-128 CBC"),
    # -des-ede3-cbc -md md5
    ("U2FsdGVkX18Vueg3y8tS6ZmLknQkvI8TgwssFFqiBA9l8FlDwlaPq+CeEz7cIZuFYMu7aI+uuxI=", "geocache", {}, "Triple DES-192 CBC"),
    # -aes-256-cbc -pbkdf2
    ("U2FsdGVkX18KHWnwQV4foluwXvYENyzpb9dXcwdUXT5QKfLMUx/lO3lXTPMdvuKvGJTxRbQ1Of7ncPZEGqQdIg==", "geocache", {}, "AES-256 CBC"),
    # -aes-128-ecb -K 000102…0f
    ("wluGWCIWLeJmB8rD4ec+8uor5GkuiuaxOl/r6/ucfQo/vdrLVS9WGvydZColntZ4", "000102030405060708090a0b0c0d0e0f", {}, "AES-128 ECB"),
    # -aes-256-cbc, clé texte de 32 octets, IV donné
    ("1ULmIcNIUHINK6Dd0fAsCInHMPEjEJ1sFWPPdxZntzpThncCplk1mkuBAEzCxPoy", "cachecachecachecachecachecache12",
     {"iv": "0f0e0d0c0b0a09080706050403020100"}, "AES-256 CBC"),
    ("xU4RxKP1OoHSeFc6RxcjBulJudr7Vm/1FRnNkMqG+Zf2", "cleSecrete123456", {"iv": "00000000000000000000000000000001"}, "AES-128 CTR"),
    ("05725bd53ed1a459b06174399216746ad2443918bb19ad3e1b006919b087cdd565", "cleSecrete123456",
     {"iv": "000102030405060708090a0b0c0d0e0f"}, "AES-128 CFB"),
    ("05725bd53ed1a459b06174399216746ac17f9d9590111df72b385bfdf4100b71a0", "cleSecrete123456",
     {"iv": "000102030405060708090a0b0c0d0e0f"}, "AES-128 OFB"),
    ("328RpQoLz3/GAtoUgO7pImXzh0Wx5C8K6NCQ1xwlAN4c9h0L6uPe7w==", "motdepas", {}, "DES-64 CBC"),  # IV nul
    ("df6f11a50a0bcf7f7c8759851cca3ff69dba6619337c1dc347f7b1f926b3e0ef79f224b7061994f5", "motdepas", {}, "DES-64 ECB"),
    ("rllQDKe20WuEMMtScERrG7uVWxa2udyE5IMHq7r0i22A+7ltnZZm7g==", "unecletroisfoisplus24oct", {}, "Triple DES-192 ECB"),
    ("d0a43a12bc504553ed4df1448aa785ed29ea06b3f5d34ea2933f6ed6d75dc1294b", "geocache-secrets", {}, "RC4-128"),
    ("dQtbBHyDRIATGQbDbO59RqBUFZfpiqV4gbrqp50FlQpV+db697T97w==", "blowfishkey12345", {"iv": "0001020304050607"}, "Blowfish-128 CBC"),
]


def _run(**inputs):
    return ModernCipherPlugin().execute(inputs)


def test_standard_vectors():
    aes = M.AES.new(bytes.fromhex("000102030405060708090a0b0c0d0e0f"), M.AES.MODE_ECB)
    assert aes.encrypt(bytes.fromhex("00112233445566778899aabbccddeeff")).hex() == "69c4e0d86a7b0430d8cdb78070b4c55a"  # FIPS-197
    des = M.DES.new(bytes.fromhex("133457799BBCDFF1"), M.DES.MODE_ECB)
    assert des.encrypt(bytes.fromhex("0123456789ABCDEF")).hex() == "85e813540f0ab405"


@pytest.mark.parametrize("key, plain, cipher", [
    (b"Key", b"Plaintext", "bbf316e8d940af0ad3"),
    (b"Wiki", b"pedia", "1021bf0420"),
    (b"Secret", b"Attack at dawn", "45a01f645fc35b383552544b9bf5"),
])
def test_rc4_wikipedia_vectors(key, plain, cipher):
    assert M.rc4(key, plain).hex() == cipher


@pytest.mark.parametrize("cipher, key, extra, description", OPENSSL_VECTORS)
def test_openssl_vectors_decoded_without_options(cipher, key, extra, description):
    result = _run(text=cipher, key=key, **extra)
    assert result["status"] == "ok"
    assert result["results"][0]["text_output"] == PLAIN
    assert result["results"][0]["metadata"]["description"] == description


def test_wrong_key_gives_nothing():
    assert _run(text=OPENSSL_VECTORS[0][0], key="mauvaise")["status"] == "error"
    assert _run(text=OPENSSL_VECTORS[5][0], key="mauvaise")["status"] == "error"


@pytest.mark.parametrize("algorithm, block_mode, key", [
    ("aes", "cbc", "0123456789abcdef"), ("aes", "ecb", "0123456789abcdef0123456789abcdef"), ("aes", "ctr", "0123456789abcdef"),
    ("des", "cbc", "motdepas"), ("3des", "cfb", "unecletroisfoisplus24oct"), ("blowfish", "ofb", "blowfishkey"),
    ("rc4", "auto", "Wiki"),
])
def test_round_trip(algorithm, block_mode, key):
    text = "Nord 48° 51.234 — à côté du banc"
    encoded = _run(text=text, mode="encode", algorithm=algorithm, block_mode=block_mode, key=key)["results"][0]["text_output"]
    assert _run(text=encoded, key=key, algorithm=algorithm)["results"][0]["text_output"] == text


@pytest.mark.parametrize("kdf", ["openssl_md5", "openssl_sha256", "openssl_pbkdf2"])
def test_passphrase_round_trip(kdf):
    encoded = _run(text="Cherchez sous la pierre", mode="encode", key="mot de passe", key_derivation=kdf)
    cipher = encoded["results"][0]["text_output"]
    assert cipher.startswith("U2FsdGVkX1")
    assert _run(text=cipher, key="mot de passe")["results"][0]["text_output"] == "Cherchez sous la pierre"


def test_given_iv_is_used_and_not_prepended():
    encoded = _run(text="abc", mode="encode", key="0123456789abcdef", iv="00" * 16, output_format="hex")
    assert len(encoded["results"][0]["text_output"]) == 32  # un seul bloc, sans IV en tête


def test_key_fitting_options():
    aes = M.ALGORITHMS["aes"]
    assert [how for _k, how in M.fitted_keys(b"geocache", aes, "auto")] == [
        "complétée par des zéros à 16 octets", "SHA-256 de la clé (32 octets)", "MD5 de la clé (16 octets)"]
    encoded = _run(text="secret", mode="encode", key="geocache", key_derivation="sha256")["results"][0]["text_output"]
    assert _run(text=encoded, key="geocache")["results"][0]["metadata"]["key_fit"] == "SHA-256 de la clé (32 octets)"


def test_encode_rejects_a_key_of_the_wrong_size():
    assert _run(text="secret", mode="encode", key="trop court")["status"] == "error"


def test_ciphertext_must_be_base64_or_hex():
    assert _run(text="ceci n'est pas un chiffré !", key="geocache")["status"] == "error"
