"""Tests du plugin brainfuck_derivatives.

Les exemples « Hello World » sont ceux des pages de chaque langage sur esolangs.org.
"""

from plugins.testing import load_plugin_class, load_plugin_module

Plugin = load_plugin_class(__file__)
bfd = load_plugin_module(__file__)

WIKI_EXAMPLES = {
    'ternary': ('11111111111111110201111111110201111101111111011111110111000000001012011101110110010111020012\n00101201012001101010201111111111111120201111112001012000102000201111112010101010101020101010\n1010101010200101112001111120', 'Hello World!\n'),
    'fluffle_puff': ('pfpfpfpfpfpfpfpfpfpf*gasp*bpfpfpfpfpfpfpfbpfpfpfpfpfpfpfpfpfpfbpfpfpfbpfttttbl*pomf*bpfpf!bpf!pfpfpfpfpfpfpf!!pfpfpf!bpfpf!ttpfpfpfpfpfpfpfpfpfpfpfpfpfpfpf!b!pfpfpf!blblblblblbl!blblblblblblblbl!bpf!b!', 'Hello World!\n'),
    'german': ('ADDITION\nSCHLEIFENANFANG\nSUBTRAKTION\nSUBTRAKTION\nRECHTS\nSUBTRAKTION\nSCHLEIFENANFANG\nRECHTS\nRECHTS\nADDITION\nRECHTS\nSUBTRAKTION\nSUBTRAKTION\nSUBTRAKTION\nSUBTRAKTION\nSUBTRAKTION\nLINKS\nLINKS\nSCHLEIFENENDE\nLINKS\nSUBTRAKTION\nSUBTRAKTION\nLINKS\nSUBTRAKTION\nSUBTRAKTION\nSUBTRAKTION\nSCHLEIFENENDE\nRECHTS\nSUBTRAKTION\nAUSGABE\nRECHTS\nRECHTS\nRECHTS\nADDITION\nAUSGABE\nRECHTS\nRECHTS\nAUSGABE\nAUSGABE\nADDITION\nADDITION\nADDITION\nSCHLEIFENANFANG\nAUSGABE\nRECHTS\nSCHLEIFENENDE\nLINKS\nLINKS\nLINKS\nLINKS\nAUSGABE\nADDITION\nADDITION\nADDITION\nAUSGABE\nSUBTRAKTION\nSUBTRAKTION\nSUBTRAKTION\nSUBTRAKTION\nSUBTRAKTION\nSUBTRAKTION\nAUSGABE\nLINKS\nLINKS\nSUBTRAKTION\nAUSGABE\nRECHTS\nRECHTS\nRECHTS\nRECHTS\nADDITION\nAUSGABE', 'Hello, World!'),
    'htpf': ('=&//>/&>>=>/////<<;<//<///;>/">>>=">>""===&">;<<<<"==="//////"<</">>>>="', 'Hello, World!'),
    'roadrunner': ('mEEp mEEp mEEp mEEp mEEp mEEp mEEp mEEp mEEp mEEp mEEP meeP mEEp mEEp mEEp mEEp mEEp mEEp mEEp meeP mEEp mEEp mEEp mEEp mEEp mEEp mEEp mEEp mEEp mEEp meeP mEEp mEEp mEEp meeP mEEp Meep Meep Meep Meep MeeP MEEp meeP mEEp mEEp MEEP meeP mEEp MEEP mEEp mEEp mEEp mEEp mEEp mEEp mEEp MEEP MEEP mEEp mEEp mEEp MEEP meeP mEEp mEEp MEEP Meep Meep mEEp mEEp mEEp mEEp mEEp mEEp mEEp mEEp mEEp mEEp mEEp mEEp mEEp mEEp mEEp MEEP meeP MEEP mEEp mEEp mEEp MEEP MeeP MeeP MeeP MeeP MeeP MeeP MEEP MeeP MeeP MeeP MeeP MeeP MeeP MeeP MeeP MEEP meeP mEEp MEEP meeP MEEP', 'Hello World!\n'),
    'pewlang': ('\npEw PeW peW peW pew peW PeW pew pew pEw pew peW peW peW peW peW Pew Pew PEW Pew peW peW Pew peW peW peW PEW pew peW pEW pew pew pew pEw pEW pew pew pEW pEW pEw pEw pEw PeW pEW pew PEW Pew Pew Pew Pew pEW pEw pEw pEw pEW peW peW peW peW peW peW pEW Pew Pew peW pEW pew pew pew pew pEw pEW\n', 'Hello, World!'),
    'alphuck': ('eeeeeeeepaeeeepaeeaeeeaeeeaeccccisaea\neaiaaepcscisaajaiiijeeeeeeejjeeejaajcijcjeeej\niiiiiijiiiiiiiijaaejaeej', 'Hello World!\n'),
    'binaryfuck': ('100000000000000000000000000000011001000000000000000000000001000000000000000000000000000000001000000000001000001101101101100111101000000010001000010000000000000000000000010010000000000010001000000010001101100 0000000000000000000000000000000000000000000100010100000000000100001001001001001001100001001001001001001001001100010000100010100', 'Hello World!\n'),
    'triplet': ('001 111 111 111 111 111 111 111 111 111 110 100 111 111 111 111 111 111 111 111 001 000 011 100\n010 001 111 111 111 111 111 111 111 110 100 111 111 111 111 001 000 011 100 111 010 111 111 111\n111 111 111 111 010 010 111 111 111 010 001 001 001 111 111 111 111 111 111 111 111 110 100 111\n111 111 111 001 000 011 100 010 001 001 001 111 111 111 111 111 111 111 111 111 111 110 100 111\n111 111 111 111 111 111 111 111 001 000 011 100 000 000 000 010 100 100 100 100 010 111 111 111\n010 000 000 000 000 000 000 010 000 000 000 000 000 000 000 000 010 001 001 111 010', 'Hello World!'),
    'morsefuck': ('.--..-..-..-..-..-..-..-..-----..--...-..-..-..-..-..-..-..-\n..-.--...--.-.-.--.--..-.---..---..-.....-..-.--..-..-.--..-\n..-..----.------...--..-..-..---.--...-..-..-.--...--.--....\n.---..-..-..-..-..-.-.---...--..-..-..--.--.-..-..-..--.-.--\n-..-.---.--...----.-----..-.--..-....--.--...--.-..-..-..-..\n-..-..-..-..-..-..-..-..-..-..-.-.--.---.-..-..-..--.--..-..\n-..-..-..-..-.--..-..-..-..-..-..-..-..-.-.--..--.-.--..--.-', 'Hello World!\n'),
    'nagawooski': ('\nwoowoowoowoowoowoowoowoooownawoowoowoowoooownawoowoonawoowoowoonawoowoowoonawooga\ngagagaskiiksnawoonawoonaskinanawoooowgaiksgaskiiksnana\nannaskiskiskianwoowoowoowoowoowoowooananwoowoowooannanaangaskianga\nanwoowoowooanskiskiskiskiskiskianskiskiskiskiskiskiskiskiannanawooannawoowooan', 'Hello World!\n'),
    'screamcode': ('FUCK FUCK FUCK FUCK FUCK FUCK FUCK FUCK FUCK FUCK\nOW AAAH FUCK FUCK FUCK FUCK FUCK FUCK FUCK AAAH\nFUCK FUCK FUCK FUCK FUCK FUCK FUCK FUCK FUCK FUCK\nAAAH FUCK FUCK FUCK AAAH FUCK AAAAGH AAAAGH AAAAGH\nAAAAGH SHIT OWIE AAAH FUCK FUCK !!!!!! AAAH FUCK\n!!!!!! FUCK FUCK FUCK FUCK FUCK FUCK FUCK !!!!!!\n!!!!!! FUCK FUCK FUCK !!!!!! AAAH FUCK FUCK !!!!!!\nAAAAGH AAAAGH FUCK FUCK FUCK FUCK FUCK FUCK FUCK\nFUCK FUCK FUCK FUCK FUCK FUCK FUCK FUCK !!!!!! AAAH\n!!!!!! FUCK FUCK FUCK !!!!!! SHIT SHIT SHIT SHIT\nSHIT SHIT !!!!!! SHIT SHIT SHIT SHIT SHIT SHIT SHIT\nSHIT !!!!!! AAAH FUCK !!!!!! AAAH !!!!!!', 'Hello World!\n'),
    'colonoscopy': (';;};;;};;;};;;};;;};;;};;;};;;};{{;;};;;};;;};;;};;;};{{;;};;;};;;};;};;;};;;};;;};;};;;};;;};;;};;};;;};;{;;{;;{;;{;;;{;}};;};;;};;};;;};;};;;{;;};;};;;};{{;;{;}};;{;;;{;}};;};;};;;;};;};;;{;;;{;;;{;;;;};;;};;;};;;};;;};;;};;;};;;};;;;};;;;};;;};;;};;;};;;;};;};;};;;;};;{;;;{;;;;};;{;;;;};;;};;;};;;};;;;};;;{;;;{;;;{;;;{;;;{;;;{;;;;};;;{;;;{;;;{;;;{;;;{;;;{;;;{;;;{;;;;};;};;};;;};;;;};;};;;};;;};;;;};', 'Hello World!\n'),
    'mierda': ('Mas Iniciar Bucle Menos Menos Derecha Menos Iniciar Bucle Derecha\nDerecha Mas Derecha Menos Menos Menos Menos Menos Izquierda Izquierda\nTerminar Bucle Izquierda Menos Menos Izquierda Menos Menos Menos\nTerminar Bucle Derecha Menos Decir Derecha Derecha Derecha Mas Decir\nDerecha Derecha Decir Decir Mas Mas Mas Iniciar Bucle Decir Derecha\nTerminar Bucle Izquierda Izquierda Izquierda Izquierda Decir Mas Mas\nMas Decir Menos Menos Menos Menos Menos Menos Decir Izquierda Izquierda\nMenos Decir Derecha Derecha Derecha Derecha Mas Decir', 'Hello, World!'),
    'btjzxg': ('quabtjrtfrtffrtfbtjffquafrtfrtfrtfrtfrtfrqirqizxgrqirtfrtfrqirtfrtfrtfzxgfrtflvfffqualvfflvlvquaquaquabtjlvfzxgrqirqirqirqilvquaquaqualvrtfrtfrtfrtfrtfrtflvrqirqirtflvffffqualv', 'Hello, World!'),
}


def run(text, **inputs):
    inputs["text"] = text
    return Plugin().execute(inputs)


def test_wiki_hello_world_examples():
    """Chaque exemple officiel s'exécute, avec la variante choisie comme en reconnaissance automatique."""
    for key, (code, expected) in WIKI_EXAMPLES.items():
        chosen = run(code, variant=key)
        assert chosen["status"] == "ok" and chosen["results"][0]["text_output"] == expected, key
        auto = run(code)["results"][0]
        assert auto["parameters"]["variant"] == key and auto["text_output"] == expected, key


def test_round_trip_and_detection_for_every_variant():
    secret = "Rendez-vous au vieux chêne : N 48° 51.123"
    for dialect in bfd.DIALECTS:
        code = run(secret, mode="encode", variant=dialect.key)["results"][0]["text_output"]
        top = run(code)["results"][0]
        assert top["text_output"] == secret, dialect.key
        assert top["parameters"]["variant"] == dialect.key, dialect.key


def test_verified_tables():
    table = lambda key: {op: tok for tok, op in bfd.DIALECTS_BY_KEY[key].table().items()}
    # GERMAN d'après sa page (GC Wizard inverse gauche/droite et entrée/sortie).
    assert table("german")[">"] == "rechts" and table("german")["."] == "ausgabe"
    assert table("german_gcwizard")[">"] == "links" and table("german_gcwizard")["."] == "eingabe"
    # PewLang : pEW = sortie d'après sa page ; Ternary : 20 = sortie ; Fluffle Puff : pf = +.
    assert bfd.DIALECTS_BY_KEY["pewlang"].table()["pEW"] == "."
    assert table("ternary")["."] == "20" and table("fluffle_puff")["+"] == "pf"
    # Deux écritures acceptées pour ScreamCode et UwU.
    scream = bfd.DIALECTS_BY_KEY["screamcode"].table()
    assert scream["fuck"] == scream["f*ck"] == "+" and scream["what?!"] == ","
    assert bfd.DIALECTS_BY_KEY["uwu"].table()["-w-"] == bfd.DIALECTS_BY_KEY["uwu"].table()["¯w¯"] == "]"


def test_hohoho_and_binaryfuck_forms():
    code = run("OK", mode="encode", variant="hohoho")["results"][0]["text_output"]
    assert code.startswith("HoHoHo!") and run(code)["results"][0]["text_output"] == "OK"
    assert run(code.replace(" ", "").replace("!", ""))["results"][0]["text_output"] == "OK"
    binary = run("OK", mode="encode", variant="binaryfuck")["results"][0]["text_output"].replace(" ", "")
    assert run("1" + binary, variant="binaryfuck")["results"][0]["text_output"] == "OK"   # « 1 » de tête


def test_errors():
    assert run("Une phrase ordinaire qui ne programme rien du tout.")["status"] == "error"
    assert run("x", variant="inconnue")["status"] == "error"
    assert run("")["status"] == "error"
