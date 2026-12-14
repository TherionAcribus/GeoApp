from __future__ import annotations

import random

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

EnigmaPlugin = load_plugin_class(__file__)
MAIN = load_plugin_module(__file__)
ENGINE = load_plugin_module(__file__, "enigma_engine.py")


def _run(**inputs):
    return EnigmaPlugin().execute(inputs)


def _ok(**inputs):
    result = _run(**inputs)
    assert result["status"] == "ok", result["summary"]
    return result


def _letters(text: str) -> str:
    return ENGINE.normalize_letters(text)


# ----------------------------------------------------------------------
# Vecteurs de référence (cryptii, vérifiés sur cryptomuseum et sur une
# vraie machine ; messages authentiques de U-Boot pour le M4)
# ----------------------------------------------------------------------
PLAIN = (
    "boot klar x bei j schnoor j etwa zwo siben x nov x sechs nul cbm x proviant bis zwo nul x dez x "
    "benoetige glaeser y noch vier klar x stehe marqu bruno bruno zwo funf x lage wie j schaefer j x "
    "nnn www funf y eins funf mb steigend y gute sicht vvv j rasch"
)

# (modèle, rotors, positions 1-26, bagues 1-26, réflecteur, connexions, décalage du réflecteur, clair, chiffré)
VECTORS = [
    ("I", "I II III", [13, 3, 11], [1, 1, 1], "B", "", 0,
     "the quick brown fox jumps over 13 lazy dogs.", "apzmt ckvko hohmv inhkw rnalk jktsh dem"),
    ("M3", "I II III", [13, 5, 21], [1, 1, 1], "B", "", 0, "aaaaa", "gdxtz"),
    ("M3", "VI I III", [1, 17, 12], [1, 1, 1], "B", "bq cr di ej kw mt os px uz gh", 0, PLAIN,
     "wgrxm sigyv zmlnn uqgvh ytftd qdyzd ttcgh fgycm ylujp wukxc gdwjc mjkmm tcxxf rvapd deykj ahrjj sqyil "
     "ttzfe gggla khejr tqoqk pmapf pdgoq zcqho qttpx apdro fdoul uwbnd fwuvs gwvdy jloob nqoam wjeba eihlb "
     "gteph hgpst qdmat ccffw yvhvu x"),
    ("M3", "VII VIII V", [1, 13, 26], [1, 1, 1], "C", "", 0, "thequ ickbr ownfo xjump sover lazyd ogs",
     "aajrl afwxd zskuu qcjrg qiptv qpacp awg"),
    ("M4", "Beta II IV I", [22, 10, 14, 1], [1, 1, 1, 22], "B", "at bl df gj hm nw op qy rz vx", 0,
     "vonv onjl ooks jfff ttte inse insd reiz woyy eins neun inha ltxx beia ngri ffun terw asse rged ruec ktyw "
     "abos xlet zter gegn erst andn ulac htdr einu luhr marq uant onjo tane unac htse chsd reiy zwoz wonu lgra "
     "dyac htsm ysto ssen achx eins vier mbfa ellt ynnn nnno oovi erys icht eins null",
     "nczw vusx pnym imhz xmqx sfwx wlkj ahsh nmco obak uqpm kcsm hkse inju sblk iosx ckub hmll xcsj usrr dvko "
     "hulx wccb gvli yxeo ahxr hkkf vdre wezl xoba fgyu jquk grtv ukam eurb veks uhhv xyha bcjw makl fklm yfvn "
     "rizr vvrt kofd anjm olbg flle oprg tflv rhow opbe kvwm uqfm pwpa rmfh agkx iibg"),
    ("M4", "Gamma IV III VIII", [22, 13, 7, 3], [1, 1, 3, 21], "B", "ch ej nv ou ty lg sz pk di qb", 0,
     "qbhe wtdf eqit kuwf quhl iqqg vygr sdoh dcob fmdh xsko fpao drsv bere iqzv edax shoh biym ciiz skgn dlnf "
     "kfvl wwhz xzgq xwss pwls oqxe ance ljyj cetz tlst twmt obwx ufqx xcen xqqx xcbx xxaw xoho ypdn luxm gozf "
     "zbfl oxjn sstl phxj dyss bnbo zlvp xjba tnnj dlck kbzn rstk pmpn vsre tkoi ztvs dbsy pzeb sjlo dsjg cxfj "
     "venz tqtf i",
     "komx bdmx uuub oote yfxd xuuu ausb ilvu nyyz wose chsx uuuf lott xvvv uuur wodr eise chsv ierk krem askk "
     "mitu uvzw odre ifuv fyew hsyu uuzw odre ifun fzwo yuuf zwln reit bnfp oebt byua vzwo zrzi funf nyan yuur "
     "ofdd eeis efhs nulf uuzg wrdq eise chsd reiu nduu uzwo drei sech sfun fein scec hsuh rwar nemu onde ausn "
     "acze iglh l"),
    ("D", "III II I", [1, 17, 12], [2, 3, 4], "UKW", "", 3, PLAIN,
     "naddr epxco cfqvk vtibm zabnh qyapp vlsyv cgqtu rzfri uhzwc ftcrg typgq bepkv valrn smdnr pahuk gehpp "
     "xgihu phtov pglog cekly bjarh zcfyh xhgkj fxnmg ogtik wnfzj wjtuu kdptz qzfhh qjyku mywwf eijun wkdmq "
     "phzci kwded agcsf msdzz eqpog z"),
    ("KS", "I III II", [1, 6, 1], [13, 20, 9], "UKW", "", (7 - 25) % 26, PLAIN,
     "cpyxo ejays krqnd stlik ehsol eqglw pvjah tltks iahvd gktbc unxnn ihfkl edhxa fmcpx kypmd uxajr vsrqz "
     "lyipd kdzrk tsezp oivyp pjtnu dpkkk uzopl pvets pbfxh nhlgv whbzp nmohm sbbyf hmleb yembt djope eugin "
     "rtvns hwuof jzcne exoyo vcsqq m"),
    ("KR", "II III I", [22, 18, 16], [8, 22, 21], "UKW", "", (10 - 16) % 26, PLAIN,
     "cncno zbgcj tqmpw exdtm lkpxf abyib lbpmx bewro kdpqk xgqog oqjpo gxoxs onyka yoepk jqmso fseve cvjml "
     "ubsae gljaa dpeuw vfbbg yoprs xrvhx luuvz iydns kdlcm omfkn chlnh bqtvp frfqr gdmvq fhbzs gaxlw tjyzo "
     "jvasq wghhm rtqae ouxgl whuqr c"),
    ("T", "V VII II", [22, 25, 15], [8, 25, 25], "UKW", "", 13, PLAIN,
     "ipppb cnkhd xezbe kzhjw zaysd jldlq jwmey theau pqaix pxuhq dorzu uyepp xnuyo vskmr dczuo usgxo plfki "
     "wiwvc xwpqx gtfqp nzafp xfeta obmma eemjc skaxj zdvjb euzyb cnpji nxtap gqisc qthhw zfkrf lddbl qnpgy "
     "rxobd jcbre uteuf mxfek wlcgq m"),
    ("N", "II III I", [7, 18, 17], [3, 5, 21], "UKW", "", 0, PLAIN,
     "lxjyl vugix wxrfq ydfae yqhto dttxv mbglk vohmb uqffh iepve bpfly gqduq ygujc oxuoc eynjt jwlzh tpjxu "
     "khhnx zhwcl gphui izwfu wsuzp ollmh wrsll edwka letaa rtmfv uzxyg degtc huitb hgezb krpti xjeqt bdcnl "
     "caydc psqrs nnyms xaepc gxldy x"),
    ("Z", "II III I", [7, 18, 17], [3, 5, 21], "UKW", "", 13, PLAIN,
     "cssfs pfigp nczhl oznbo ckyqj yrmlh ulcfy amsjx hibgs wgiby xgcqb mmssv cujkx svvvb hrotj eplxl qssmb "
     "usneo mgeff aptjb utari wbols tiowi jgxps usosf ugvbs qiqqc olihq wrkgt ghkqk yrone chqti pqcig enrvn "
     "knajx bzwss jgepi auspi iwjxf b"),
    ("G111", "II V I", [7, 18, 17], [3, 5, 21], "UKW", "", 13, PLAIN,
     "rjucc xxsud uvzbr ivbef btplu omcxw mxoig lqywb isigt dkoqo lzjtc zfihl mqjyy qjrrz vgahh gllot jcviq "
     "wcquj bdrpc jsxhc spdaf dlxfq rfhpv ofeix jxtfm gnore bvjmb hamge pylrd hlaix hrmgy rokvp zabvx dbxut "
     "qcglm mtvzt vhjap aedwy zmttm l"),
    ("G312", "II III I", [7, 18, 17], [3, 5, 21], "UKW", "", 13, PLAIN,
     "utxpn hnade ffwwb lvwbh znszd eocte yokzm viiaa tynod efuys slwke pqrav nbepu hyspa evhxq kydob qqqsd "
     "briie iqxhs mmchl sigan ngerd ggwga yratn dqoez wmbif psnki hkobb uokef ubfiv lkyzy vhlkw cmbmz gldug "
     "wnovd cbakz zlkrd qxfzw dmzix t"),
    ("G260", "II III I", [7, 18, 17], [3, 5, 21], "UKW", "", 13, PLAIN,
     "plire qoovl koejf jdlrx huwlb sjbzs rzulk usozv zxmpi cdcfm qjwun fuarh ijqll izgho qsgcv arzvw gxznt "
     "niwjw cuzsh tfcqj fnlxy vheqs mijws kpgzd ybuck inhoh avzlq egugm ivqem nhzwu lpafq rympp yirax qxpwv "
     "dxtmf swbdo oslti sejrn xuhpk q"),
]


@pytest.mark.parametrize("vector", VECTORS, ids=[f"{v[0]}-{i}" for i, v in enumerate(VECTORS)])
def test_reference_vectors(vector) -> None:
    model, rotors, positions, rings, reflector, plug, refl, plain, cipher = vector
    common = dict(
        model=model, rotors=rotors, positions=" ".join(map(str, positions)), rings=" ".join(map(str, rings)),
        reflector="auto" if reflector == "UKW" else reflector, plugboard=plug, reflector_position=str(refl + 1),
        indicator="none", output_format="raw",
    )
    encoded = _ok(text=plain, mode="encode", **common)["results"][0]["text_output"]
    assert encoded == _letters(cipher)
    decoded = _ok(text=cipher, mode="decode", **common)["results"][0]["text_output"]
    assert decoded == _letters(plain)


def test_double_step_anomaly() -> None:
    # Rotors I II III en A D U : après 4 lettres, A D U -> B F Y (le rotor du milieu fait deux pas de suite).
    key = ENGINE.EnigmaKey(ENGINE.MODELS["I"], ("I", "II", "III"), (0, 0, 0), (0, 3, 20), "B")
    machine = ENGINE.EnigmaMachine(key)
    machine.process([0, 0, 0, 0])
    assert ENGINE.format_letters(machine.positions) == "B F Y"


def test_m4_greek_rotor_never_steps() -> None:
    key = ENGINE.EnigmaKey(ENGINE.MODELS["M4"], ("BETA", "I", "II", "III"), (0, 0, 0, 0), (0, 16, 4, 21), "B")
    machine = ENGINE.EnigmaMachine(key)
    machine.process([0] * 2000)
    assert machine.positions[0] == 0


def test_enigma_never_encrypts_a_letter_to_itself_and_is_reciprocal() -> None:
    common = dict(model="M3", rotors="II IV V", rings="B U L", positions="X Q Z", reflector="C",
                  plugboard="AV BS CG DL FU HZ IN KM OW RX", indicator="none", output_format="raw")
    plain = "A" * 300
    cipher = _ok(text=plain, mode="encode", **common)["results"][0]["text_output"]
    assert "A" not in cipher
    assert _ok(text=cipher, **common)["results"][0]["text_output"] == plain


# ----------------------------------------------------------------------
# Clé de message
# ----------------------------------------------------------------------
GEOCOIN = (
    "SJDSF TTVWB ZXPDU MYUCR NPLNO QDURZ LAVGX OGURQ IORHN RDKMA IKVUV CXBSH DELVX IIEHC RMJPQ WJIAN TPWNK "
    "DRGPB BEKPS PDCZB NTFKU WBY"
)
GEOCOIN_SETTINGS = dict(model="M3", rotors="I VI III", rings="F U E", reflector="C",
                        plugboard="WS RF ZH BU DC GN JM AE")
GEOCOIN_PLAIN = "CONGRATULATIONYOUHAVEDECRYPTSUCCESSFULTHEENIGMAGEOCOINBYFERANDERIPLEASEVISITMISSIONENIGMAINSWITZERLAND"


def test_geocoin_doubled_message_key_is_detected() -> None:
    # Vecteur de GC Wizard (GeoCoin Enigma) : GEOGEO puis le message à la position G E O.
    result = _ok(text=GEOCOIN, positions="E G C", **GEOCOIN_SETTINGS)
    best = result["results"][0]
    assert best["text_output"] == GEOCOIN_PLAIN
    assert best["parameters"]["message_key"] == "G E O"
    assert result["results"][1]["text_output"].startswith("GEOGEO")


def test_geocoin_forced_doubled_and_keep_layout() -> None:
    result = _ok(text=GEOCOIN, positions="E G C", indicator="doubled", keep_other_chars=True, **GEOCOIN_SETTINGS)
    assert result["results"][0]["text_output"].startswith("CONG RATUL ATION")


def test_encode_with_doubled_message_key_round_trips() -> None:
    encoded = _ok(text="Congratulation you have decrypt successful the Enigma GeoCoin by Ferander i please "
                       "visit mission Enigma in Switzerland",
                  mode="encode", positions="E G C", message_key="GEO", indicator="doubled", output_format="raw",
                  **GEOCOIN_SETTINGS)
    assert encoded["results"][0]["text_output"] == _letters(GEOCOIN)


def test_header_indicator() -> None:
    common = dict(model="I", rotors="III I II", rings="X M V", plugboard="AM FI NV PS TU WZ", reflector="A")
    encoded = _ok(text="Le tresor est sous le grand chene", mode="encode", positions="W Z A", message_key="SXT",
                  indicator="none", output_format="raw", **common)
    indicator = encoded["results"][0]["parameters"]["indicator"]
    assert len(indicator) == 3
    decoded = _ok(text=encoded["results"][0]["text_output"], positions="W Z A", indicator_letters=indicator, **common)
    assert decoded["results"][0]["text_output"] == "LETRESORESTSOUSLEGRANDCHENE"
    assert decoded["results"][0]["parameters"]["message_key"] == "S X T"


def test_single_indicator_in_text() -> None:
    common = dict(model="I", rotors="I IV V", positions="K D O", output_format="raw")
    encoded = _ok(text="Rendez vous au vieux moulin", mode="encode", message_key="BCD", indicator="single", **common)
    decoded = _ok(text=encoded["results"][0]["text_output"], indicator="single", **common)
    assert decoded["results"][0]["text_output"] == "RENDEZVOUSAUVIEUXMOULIN"


# ----------------------------------------------------------------------
# Lecture des réglages
# ----------------------------------------------------------------------
def test_settings_syntax() -> None:
    m3, m4 = ENGINE.MODELS["M3"], ENGINE.MODELS["M4"]
    assert ENGINE.parse_rotor_order("2-4-5", m3) == ["II", "IV", "V"]
    assert ENGINE.parse_rotor_order("245", m3) == ["II", "IV", "V"]
    assert ENGINE.parse_rotor_order("viii, i, ?", m3) == ["VIII", "I", None]
    assert ENGINE.parse_rotor_order("II IV I", m4) == ["BETA", "II", "IV", "I"]
    assert ENGINE.parse_rotor_order("γ II IV I", m4) == ["GAMMA", "II", "IV", "I"]
    assert ENGINE.parse_letter_values("01 12 22", 3, "x") == [0, 11, 21]
    assert ENGINE.parse_letter_values("011222", 3, "x") == [0, 11, 21]
    assert ENGINE.parse_letter_values("a?c", 3, "x") == [0, None, 2]
    assert ENGINE.parse_letter_values("?", 3, "x") == [None, None, None]
    assert ENGINE.parse_plugboard("at-bl, df") == [(0, 19), (1, 11), (3, 5)]
    with pytest.raises(ValueError):
        ENGINE.parse_rotor_order("I I III", m3)
    with pytest.raises(ValueError):
        ENGINE.parse_rotor_order("I II VI", ENGINE.MODELS["I"])
    with pytest.raises(ValueError):
        ENGINE.parse_plugboard("AB AC")
    with pytest.raises(ValueError):
        ENGINE.parse_letter_values("A B", 3, "x")


def test_input_errors_are_reported() -> None:
    assert _run(text="ABC", model="D", plugboard="AB")["status"] == "error"
    assert _run(text="ABC", model="I", reflector="B_thin")["status"] == "error"
    assert _run(text="ABC", model="Q")["status"] == "error"
    assert _run(text="ABC", mode="encode", positions="? A A")["status"] == "error"
    assert _run(text="   ")["status"] == "error"


def test_custom_reflector_ukw_d() -> None:
    wiring = "AQ BW CE DT FX GR HU IZ JL KO MP NS VY"
    common = dict(model="I", reflector="custom", custom_reflector=wiring, positions="Q E V", output_format="raw",
                  indicator="none")
    cipher = _ok(text="UKWDORA", mode="encode", **common)["results"][0]["text_output"]
    assert _ok(text=cipher, **common)["results"][0]["text_output"] == "UKWDORA"
    # Le réflecteur B écrit en paires donne le même résultat que le réflecteur B.
    pairs = "AY BR CU DH EQ FS GL IP JX KN MO TZ VW"
    via_pairs = _ok(text="HELLO", model="I", reflector="custom", custom_reflector=pairs, output_format="raw")
    via_b = _ok(text="HELLO", model="I", reflector="B", output_format="raw")
    assert via_pairs["results"][0]["text_output"] == via_b["results"][0]["text_output"]


def test_military_preparation() -> None:
    assert ENGINE.military_preparation("Nach Kiel, 23 Uhr.") == "NAQXKIELXZWOXDREIXUHR"
    assert ENGINE.normalize_letters("Grüße, Straße") == "GRUESSESTRASSE"


def test_output_formats() -> None:
    common = dict(model="M4", rotors="Beta II IV I", rings="A A A V", positions="V J N A", reflector="B",
                  plugboard="AT BL DF GJ HM NW OP QY RZ VX", mode="encode")
    grouped = _ok(text="VONVONJLOOKS", **common)["results"][0]["text_output"]
    assert grouped == "NCZW VUSX PNYM"
    readable = _ok(text="NCZWVUSXPNYM", output_format="x_space", **{**common, "mode": "decode"})
    assert readable["results"][0]["text_output"] == "VONVONJLOOKS"


# ----------------------------------------------------------------------
# Recherche des réglages inconnus
# ----------------------------------------------------------------------
FRENCH = ("Rendez-vous au nord quarante-huit degres cinquante et un virgule deux cent trente quatre "
          "est zero zero deux degres vingt et un")
TRUE_SETTINGS = dict(model="I", rotors="II V III", rings="D O W", positions="R E J", reflector="B",
                     plugboard="AT BL DF GJ HM NW OP QY RZ VX")


def _cipher_of(plain: str, **settings) -> str:
    return _ok(text=plain, mode="encode", output_format="raw", **settings)["results"][0]["text_output"]


def test_search_unknown_positions() -> None:
    cipher = _cipher_of(FRENCH, **TRUE_SETTINGS)
    result = _ok(text=cipher, **{**TRUE_SETTINGS, "positions": "? ? ?"})
    best = result["results"][0]
    assert best["text_output"] == _letters(FRENCH)
    assert best["parameters"]["positions"] == "R E J"
    assert best["metadata"]["search"]["complete"] is True


def test_search_unknown_reflector_rings_and_positions() -> None:
    cipher = _cipher_of(FRENCH, **TRUE_SETTINGS)
    result = _ok(text=cipher, **{**TRUE_SETTINGS, "positions": "?", "rings": "?", "reflector": "?"})
    best = result["results"][0]
    assert best["text_output"] == _letters(FRENCH)
    assert best["parameters"]["reflector"] == "UKW B"


def test_search_with_crib_at_known_position() -> None:
    plain = "Nord quarante sept degres douze virgule cinq cent"
    settings = dict(model="M3", rotors="VII I IV", rings="A A A", positions="M Q T", reflector="C")
    cipher = _cipher_of(plain, **settings)
    result = _ok(text=cipher, **{**settings, "positions": "? ? ?"}, crib="NORD", crib_position=1)
    assert result["results"][0]["text_output"] == _letters(plain)
    # Chaque résultat place bien NORD en tête.
    assert all(r["text_output"].startswith("NORD") for r in result["results"])


def test_crib_cannot_sit_on_itself() -> None:
    # Placé en 4, le « R » de NORD tomberait sur le R du chiffré (6e lettre).
    cipher = "QWEZXRUIOPASDFGHJKLM"
    result = _run(text=cipher, model="I", positions="?", crib="NORD", crib_position=4)
    assert result["status"] == "error"
    assert "elle-même" in result["summary"]
    assert "elle-même" not in _run(text=cipher, model="I", positions="?", crib="NORD", crib_position=5)["summary"]


def test_search_geocoin_ground_setting() -> None:
    # Position de départ inconnue : l'indicateur doublé GEOGEO la trahit.
    result = _ok(text=GEOCOIN, positions="? ? ?", **GEOCOIN_SETTINGS)
    best = result["results"][0]
    assert best["text_output"] == GEOCOIN_PLAIN
    assert best["parameters"]["ground_setting"] == "E G C"
    assert best["parameters"]["message_key"] == "G E O"


def test_search_too_large_is_refused_with_advice() -> None:
    result = _run(text="NCZWVUSXPNYMINHZXMQXSFWXWLKJAHSHNMCOCCAKUQPMKCSMHKSEINJUSBLKIOSXCKUBHMLLXCSJUSRRDVKOHULXWCCBGVLI",
                  model="M4", rotors="? ? ? ?", positions="?", rings="?", reflector="?")
    assert result["status"] == "error"
    assert "Fixez" in result["summary"]


def test_plugboard_cannot_be_searched() -> None:
    result = _run(text="ABCDEFGHIJKL", positions="?", plugboard="?")
    assert result["status"] == "error"


def test_fast_search_path_matches_the_simulator() -> None:
    table = ENGINE.merged_quadgrams(("fr",))
    rnd = random.Random(7)
    for model_key in ENGINE.MODELS:
        model = ENGINE.MODELS[model_key]
        for _ in range(4):
            names = rnd.sample([r.name for r in model.rotors], 3)
            rotors = ([rnd.choice(model.greek).name] if model.greek else []) + names
            rings = tuple(rnd.randrange(26) for _ in rotors)
            positions = tuple(rnd.randrange(26) for _ in rotors)
            plug = tuple(ENGINE.parse_plugboard("AT BL DF GJ")) if model.plugboard else ()
            reflector = rnd.choice(model.reflectors).name
            k = rnd.randrange(26) if model.reflector_settable else 0
            key = ENGINE.EnigmaKey(model, tuple(rotors), rings, positions, reflector, "", k, plug)
            cipher = [rnd.randrange(26) for _ in range(200)]
            plain = ENGINE.EnigmaMachine(key).process(cipher)
            plug_list = list(range(26))
            for a, b in plug:
                plug_list[a], plug_list[b] = b, a
            o = 1 if model.greek else 0
            greek = (model.greek_rotor(rotors[0]), (positions[0] - rings[0]) % 26) if model.greek else None
            tables = ENGINE._Order(model, [model.rotor(n) for n in rotors[o:]], model.reflector(reflector).wiring,
                                   greek, plug_list, range(26))
            run = tables.run_cog if model.stepping == "cog" else tables.run_lever
            score = run(cipher, *positions[o:], *rings[o:], k, table)
            assert score == pytest.approx(ENGINE.quadgram_mean(plain, table) * (len(plain) - 3))
