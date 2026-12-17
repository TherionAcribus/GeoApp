"""Tests du plugin text_steganography.

Les vecteurs « à la main » suivent le code source de chaque outil (voir stego_invisible.py) ;
ceux de Steganographr sont des sorties réelles du site neatnik.net/steganographr.
"""

from __future__ import annotations

import hashlib
import hmac

from plugins.testing import load_plugin_class, load_plugin_module

Plugin = load_plugin_class(__file__)
inv = load_plugin_module(__file__, "stego_invisible.py")
snow = load_plugin_module(__file__, "stego_snow.py")
layout = load_plugin_module(__file__, "stego_layout.py")

ZWSP, ZWNJ, ZWJ, LRM, RLM, WJ, BOM = "​", "‌", "‍", "‎", "‏", "⁠", "﻿"
COVER = "Bienvenue sur cette cache, bonne recherche à tous !"


def run(text, **inputs):
    inputs["text"] = text
    return Plugin().execute(inputs)


def best(text, **inputs):
    result = run(text, **inputs)
    assert result["status"] == "ok", result["summary"]
    return result["results"][0]


def outputs(text, **inputs):
    return [r["text_output"] for r in run(text, **inputs)["results"]]


# ─── Steganographr ──────────────────────────────────────────────────────────

def _bits(text):
    return text.replace("0", ZWSP).replace("1", ZWNJ)


def test_steganographr_real_outputs():
    # « Hi » caché dans « ab » par le site (sortie relevée telle quelle).
    hi = "a" + BOM + _bits("1001000") + WJ + _bits("1101001") + BOM + "b"
    assert best(hi)["text_output"] == "Hi"
    # Le site code chaque octet reçu : un texte envoyé en Windows-1252 se relit aussi.
    latin = "a" + BOM + WJ.join(_bits(b) for b in ("11101001", "10000000", "100000", "1111000")) + BOM + "b"
    assert best(latin)["text_output"] == "é€ x"


def test_steganographr_round_trip_utf8():
    encoded = run("N 48° 51.123 E 002° 17.456", mode="encode", encode_method="steganographr",
                  cover_text=COVER)["results"][0]["text_output"]
    assert inv.visible_text(encoded) == COVER
    top = best(encoded)
    assert top["text_output"] == "N 48° 51.123 E 002° 17.456"
    assert top["metadata"]["scheme"].startswith("Steganographr")


# ─── 330k, zwsp-steg, zero-width-lib ────────────────────────────────────────

def test_330k_reference_digits():
    # 'A' = 65 = 1001 en base 4, sur 8 chiffres : 00001001, chiffres = U+200C U+200D U+202C U+FEFF.
    assert inv.encode_330k("A") == ZWNJ * 4 + ZWJ + ZWNJ * 2 + ZWJ
    assert inv.code_length(4, 65536) == 8 and inv.code_length(3, 65536) == 11
    assert inv.code_length(2, 65536) == 16 and inv.code_length(5, 65536) == 7


def test_330k_default_and_other_alphabets():
    secret = "Rendez-vous au vieux chêne, 15h !"
    text = COVER[:9] + inv.encode_330k(secret) + COVER[9:]
    top = best(text)
    assert top["text_output"] == secret and "330k" in top["metadata"]["scheme"]
    for alphabet in ((0x200B, 0x200C), (0x200C, 0x200D, 0x202C), (0x200B, 0x200C, 0x200D, 0x200E, 0x202A)):
        hidden = inv.encode_330k(secret, alphabet)
        assert best(COVER[:3] + hidden + COVER[3:])["text_output"] == secret, alphabet


def test_zwsp_steg_full_mode():
    # 'A' = 65 = 230 en base 5, sur 7 chiffres, chiffres U+200B…U+200F.
    digits = {"0": ZWSP, "1": ZWNJ, "2": ZWJ, "3": LRM, "4": RLM}
    def encode(message):
        out = ""
        for char in message:
            value, base5 = ord(char), ""
            while value:
                value, digit = divmod(value, 5)
                base5 = str(digit) + base5
            out += "".join(digits[d] for d in base5.rjust(7, "0"))
        return out
    assert encode("A") == ZWSP * 4 + ZWJ + LRM + ZWSP
    assert best("Hello" + encode("Cache au pied du chêne") + " world")["text_output"] == "Cache au pied du chêne"


def test_zero_width_lib():
    # 'H' = 72 = 242 en base 5 ; 'i' = 105 = 410 ; chiffres U+200E U+200F U+200C U+200D U+FEFF.
    digit = {"0": LRM, "1": RLM, "2": ZWNJ, "3": ZWJ, "4": BOM}
    hidden = "".join(digit[d] for d in "242") + ZWSP + "".join(digit[d] for d in "410")
    top = best("C" + hidden + "oucou")
    assert top["text_output"] == "Hi" and top["metadata"]["scheme"].startswith("zero-width-lib")


# ─── Étiquettes, sélecteurs de variante ────────────────────────────────────

def test_unicode_tags():
    hidden = "".join(chr(0xE0000 + ord(c)) for c in "N 47 12.345")
    assert best("Un texte" + hidden + " anodin")["text_output"] == "N 47 12.345"
    assert run("abc", mode="encode", encode_method="unicode_tags", text_unused="")["status"] == "ok"
    assert run("é", mode="encode", encode_method="unicode_tags")["status"] == "error"


def test_variation_selectors():
    # Octets < 16 -> U+FE00 + octet ; sinon U+E0100 + octet - 16 (Paul Butler, 2025).
    assert inv.encode_variation_selectors("A") == chr(0xE0100 + 65 - 16)
    hidden = inv.encode_variation_selectors("Sous la pierre plate")
    assert best("😀" + hidden + " Bonne chasse")["text_output"] == "Sous la pierre plate"


def test_emoji_are_not_hidden_data():
    family = "👨‍👩‍👧 Bonjour ❤️ et 👍🏽"
    assert run(family)["status"] == "error"
    assert inv.inventory(family).ignored_emoji == 3


def test_html_entities_and_marked_letters():
    # Des entités HTML dans la description donnent les mêmes caractères.
    html = "<p>a&#65279;" + "".join("&#8203;" if b == "0" else "&zwnj;" for b in "1001000") + "&#8288;" \
        + "".join("&#8203;" if b == "0" else "&zwnj;" for b in "1101001") + "&#xFEFF;b</p>"
    assert best(html)["text_output"] == "Hi"
    # Lettres marquées : la lettre qui précède chaque caractère invisible.
    marked = "Ce sOir, la caUche est sous la pIerre."
    for letter in "OUI":
        marked = marked.replace(letter, letter.lower() + ZWSP, 1)
    assert "oui" in outputs(marked, method="invisible")


# ─── StegCloak ──────────────────────────────────────────────────────────────

ZWC = [chr(cp) for cp in inv.STEGCLOAK]


def _stegcloak(message, password="", integrity=False):
    """Encodeur de test qui suit stegcloak.js (compression LZUTF8 réduite aux littéraux)."""
    secret = bytes(~b & 0xFF for b in message.encode("utf-8"))
    flag = ZWC[2]
    payload = secret
    if password:
        from Cryptodome.Cipher import AES
        salt = b"12345678"
        material = hashlib.pbkdf2_hmac("sha512", password.encode(), salt, 10000, 48)
        iv, key = material[:16], material[16:]
        cipher = AES.new(key, AES.MODE_CTR, nonce=b"", initial_value=iv).encrypt(secret)
        if integrity:
            payload, flag = salt + hmac.new(key, secret, hashlib.sha256).digest() + cipher, ZWC[0]
        else:
            payload, flag = salt + cipher, ZWC[1]
    bits = "".join(format(b, "08b") for b in payload)
    stream = flag + "".join(ZWC[int(bits[i:i + 2], 2)] for i in range(0, len(bits), 2))
    # shrink : paire de caractères répétés n° 0 (zwc0 + zwc1), AA -> zwc4, BB -> zwc5.
    stream = stream.replace(ZWC[1] * 2, ZWC[5]).replace(ZWC[0] * 2, ZWC[4])
    return "This is" + " " + ZWC[0] + stream + "a confidential text"


def test_stegcloak_plain_encrypted_and_integrity():
    assert best(_stegcloak("Voldemort is back"))["text_output"] == "Voldemort is back"
    encrypted = _stegcloak("Voldemort is back", "mischief managed")
    locked = best(encrypted)
    assert "mot de passe nécessaire" in locked["text_output"]
    assert best(encrypted, password="mischief managed")["text_output"] == "Voldemort is back"
    checked = _stegcloak("N 48° 51.123", "pw", integrity=True)
    assert best(checked, password="pw")["text_output"] == "N 48° 51.123"
    assert "mot de passe faux" in best(checked, password="autre")["text_output"]


def test_lzutf8_pointers():
    # Pointeur sur 2 octets (110lllll 0ddddddd) puis sur 3 octets (111lllll 0ddddddd dddddddd).
    assert inv.lzutf8_decompress(b"abcd" + bytes([0xC0 | 4, 4])) == b"abcdabcd"
    assert inv.lzutf8_decompress(b"xyz!" + bytes([0xE0 | 6, 0x00, 4])) == b"xyz!xyz!xy"
    # Un octet de tête UTF-8 suivi d'un octet de continuation n'est pas un pointeur.
    assert inv.lzutf8_decompress("é".encode()) == "é".encode()


# ─── SNOW ───────────────────────────────────────────────────────────────────

def test_ice_reference_vectors():
    for level, key, plain, cipher in (
        (0, "deadbeef01234567", "fedcba9876543210", "de240d83a00a9cc0"),
        (1, "deadbeef01234567", "fedcba9876543210", "7d6ef1ef30d47a96"),
        (2, "00112233445566778899aabbccddeeff", "fedcba9876543210", "f94840d86972f21c"),
    ):
        ice = snow.IceKey(level)
        ice.set(bytes.fromhex(key))
        assert ice.encrypt(bytes.fromhex(plain)).hex() == cipher


SNOW_COVER = "Il était une fois une cache\ncachée au fond des bois.\nLes géocacheurs la cherchaient\ndepuis des années.\n" * 3


def test_snow_round_trips():
    secret = "N 48° 51.123 E 002° 17.456"
    for password in ("", "geocache"):
        for compress in ("no", "yes"):
            encoded = run(secret, mode="encode", encode_method="snow", cover_text=SNOW_COVER,
                          password=password, snow_compress=compress)["results"][0]["text_output"]
            assert [line.rstrip() for line in encoded.split("\n")[:3]] == SNOW_COVER.split("\n")[:3]
            top = best(encoded, password=password)
            assert top["text_output"] == secret, (password, compress)
            assert top["metadata"]["scheme"].startswith("SNOW")


def test_snow_value_coding():
    # Une tabulation marque le début ; 3 bits par groupe, 0 à 7 espaces (bit de poids faible d'abord).
    assert snow._value_bits(0) == [0, 0, 0] and snow._value_bits(1) == [1, 0, 0] and snow._value_bits(6) == [0, 1, 1]
    encoded, _ = snow.encode(b"A", "ligne un\nligne deux\n")
    bits, lines = snow.extract_bits(encoded)
    assert bits[:8] == [0, 1, 0, 0, 0, 0, 0, 1]


def test_snow_in_html_one_source_line():
    """Texte collé dans un éditeur visuel : une ligne par paragraphe, toutes sur une ligne de source."""
    encoded, _ = snow.encode("Sous le pont".encode(), SNOW_COVER)
    html = "".join(f"<p>{line}</p>" for line in encoded.split("\n") if line)
    assert best(html)["text_output"] == "Sous le pont"


def test_snow_wrong_password_is_not_the_message():
    encoded, _ = snow.encode("Rendez-vous au parking".encode(), SNOW_COVER, "bon")
    result = run(encoded, password="mauvais")
    assert "Rendez-vous au parking" not in [r["text_output"] for r in result.get("results", [])]


# ─── Mise en page et homoglyphes ────────────────────────────────────────────

def _spaced(words, bits):
    out = words[0]
    for word, bit in zip(words[1:], bits):
        out += ("  " if bit == "1" else " ") + word
    return out


WORDS = ("Le petit chemin longe la rivière puis monte vers le vieux moulin où une boîte attend "
         "sagement les visiteurs patients qui savent observer chaque détail du paysage autour "
         "d'eux sans se presser ni abîmer la nature environnante").split()


def test_double_spaces_bytes():
    bits = "".join(format(b, "08b") for b in b"OUEST")
    text = _spaced(WORDS * 2, bits)
    assert outputs(text)[0] == "OUEST"


def test_double_spaces_bacon():
    bits = "".join(format("ABCDEFGHIJKLMNOPQRSTUVWXYZ".index(c), "05b") for c in "NORD")
    assert "NORD" in outputs(_spaced(WORDS, bits))
    # Bacon et 8 bits : le mode automatique ne garde qu'une lecture qui ressemble à de la langue.
    assert all(len(r) >= 4 for r in outputs(_spaced(WORDS, bits)) if not r.startswith("Espaces"))


def test_space_kinds_and_trailing_lines():
    bits = "".join(format(b, "08b") for b in b"OK")
    text = WORDS[0]
    for word, bit in zip(WORDS[1:], bits):
        text += (" " if bit == "1" else " ") + word
    assert "OK" in outputs(text, method="spaces")
    lines = [f"Ligne numéro {i} du poème" + (" " if bit == "1" else "") for i, bit in enumerate(bits)]
    assert "OK" in outputs("\n".join(lines), method="spaces")


def test_homoglyphs():
    # « а », « о », « е » cyrilliques au milieu d'un texte français.
    text = "Lа cache est cachée sous une pierre ; cherchez bien prèс du vieux chêne, au nоrd."
    result = run(text, method="homoglyphs")
    assert result["status"] == "ok"
    assert "acо".replace("о", "o") in [r["text_output"] for r in result["results"]]
    assert layout.normalize_homoglyphs(text).startswith("La cache")


# ─── Inventaire, erreurs, encodage ──────────────────────────────────────────

def test_inventory_reported_when_nothing_decodes():
    noise = "Texte" + ZWSP + ZWJ + "avec" + LRM + "trois" + ZWNJ + "marques."
    assert run(noise)["status"] == "error"   # quatre caractères : trop peu en mode automatique
    result = run(noise, method="invisible")
    assert result["status"] == "ok"
    report = result["results"][-1]
    assert report["parameters"]["method"] == "inventory"
    assert "Caractères invisibles : 4" in report["text_output"]
    assert "⟨200B⟩" in report["text_output"]


def test_ordinary_text_is_an_error():
    assert run("Une phrase ordinaire sans rien de caché.")["status"] == "error"
    assert run("")["status"] == "error"
    assert run("x", method="inconnue")["status"] == "error"
    assert run("x", mode="encode", encode_method="inconnue")["status"] == "error"


def test_encode_methods_round_trip():
    secret = "Sous la souche"
    for method in ("steganographr", "k330", "variation_selectors", "unicode_tags"):
        out = run(secret, mode="encode", encode_method=method, cover_text=COVER)["results"][0]
        assert best(out["text_output"])["text_output"] == secret, method
        assert out["metadata"]["preview"]


def test_ordinary_french_description_is_silent():
    """Une vraie description : insécables typographiques, doubles espaces après les points, quelques U+200B."""
    nbsp, zwsp = "\u00a0", "\u200b"
    description = (
        f"<p>Bienvenue{nbsp}! Cette cache se trouve près de l’église.  Le parcours fait 2{nbsp}km.</p>\n"
        f"<p>Attention{nbsp}: le terrain est glissant par temps de pluie.  Prévoyez de bonnes chaussures. </p>\n"
        f"<p>Coordonnées de départ{nbsp}: N{nbsp}48°{nbsp}51.123 E{nbsp}002°{nbsp}17.456{zwsp}</p>\n"
        f"<p>Merci à tous les visiteurs et bonne chasse{nbsp}!{zwsp} </p>\n"
    ) * 3
    assert run(description)["status"] == "error"
