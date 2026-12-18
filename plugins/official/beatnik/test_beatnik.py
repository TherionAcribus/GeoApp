"""Tests du plugin beatnik.

Exemples : page Beatnik et page « Hello world program in esoteric languages » d'esolangs.org,
et dépôt Beatnik de Cat's Eye (eg/hi.beatnik).
"""

from plugins.testing import load_plugin_class, load_plugin_module

Plugin = load_plugin_class(__file__)
bk = load_plugin_module(__file__)

HELLO = 'Soars, larkspurs, rains.\nIndistinctness.\nMario snarl (nurses, natures, rules...) sensuously retries goal.\nAgribusinesses\' costs par lain ropes (mopes) autos\' cores.\nTuner ambitiousness.\nFlit.\nDour entombment.\nLegals\' saner kinking lapse.\nNests glint.\nDread, tied futures, dourer usual tumor grunts alter atonal\n  garb tries shouldered coins.\nTaste a vast lustiness.\nStile stuns gad subgroup gram lanes.\nDraftee insurer road: cuckold blunt, strut sunnier.\nRely enure pantheism: arty gain groups (genies, pan) titters, tattles, nears.\nBluffer tapes?  Idle diatom stooge!\nFeted antes anklets ague?  Remit goiter gout!\nDoubtless teared toed alohas will dull gangs\' aerials\' tails\' sluices;\nGusset ends!  Gawkier halo!\n\nEnter abstruse rested loser beer guy louts.\nCurtain roams lasso weir lupus stunt.\nTruant bears animate talon.  Entire torte originally timer.\nRedo stilt gobs.\n\nUtter centaurs;\nUrgent stars;\nUsurers (dilute);\nNoses;\nBones;\nBrig sonar graders;\nUtensil silts;\nLazies.\nFret arson veterinary rows.\n\nAtlas grunted: "Pates, slues, sulfuric manor liaising tines,\n  trailers, rep... unfair!  Instant snots!"\n\nSled rested until eatery fail.\nErgs fortitude\n  Indent spotter\nEuros enter egg.\nCurious tenures.\nTorus cutlasses.\nSarong torso earns cruel lags it reeled.\n\nEngineer: "Erase handbag -- unite ratification!"\n\noaring oaten donkeys unsold, surer rapid saltest tags\nBUTTERED TIBIA LUGS REWIRING TOILETS\nanion festers raring edit epilogues.\nDIRGE ROTOR.\nlinnet oaring.\nGORE BOOTIES.\nIroned goon lists tallest sublets --\nRiots,\nRaucous onset.\n\nIgnobly, runners\' diet anguishes sunrise loner.\nErode mob, slier switcher!\nLoaners stilt drudge pearl atoll, risking hats\' ends.\n\nRebind sitters.\n\nToga epistles -- crud lard.  (Pager purse dons souls.)\n\nglob title a curio hired rites shed suds lade grease strut arctic revs toad\nunless idlers rind stilt region land GERMICIDES SULTANA GUTS gill siting leans\nnice spurs\ntests gloves\nroused asp\n\nHoles!  Moles!  (Sores!)\nHygienists!  Scars!  (Asses!)\nSmells spell rares.\n\nCubs instant sing in parse goodies.\nRosin.  Unhelpful sisal acres.  Slope told.\nMALENESS PASTA LAB.  "Infirmary vine," rang illiterates (beans).\nRosin sours, insults truss abalones, nailed rules, helical atlases.\nDear remodeling stings mar rents.\nSunless shiner orb (silly idol.)\nClarity disses senna.\nVagabonds sauted; sloes performed gelds.\nAlter post radial lip sectioning gums.\nSaint Towellings.\nLarger aeons telephone stolid char, pal!\nBoats Dean forsook, rosters, tunas, terrariums -- united, traced.\nNude pagoda careens.'
HI = 'usual banalities\nusual banalities\napron\nusual banalities\napron\nusual banalities\napron\nusual banalities\napron\nusual banalities\napron\nbooster\n\nusual killjoy\nusual killjoy\napron\nusual killjoy\napron\nusual killjoy\napron\nusual killjoy\napron\nbooster\n'
ALPHABET = ("Ho humbuzz, Dionysus. I orgasm if I feel altruistic & alone...\n\n"
            "Llanfairpwllgwyngyllgogerychwyrndrobwllllantysiliogogogoch?! Ha!\n\n"
            "Monarchies spoil; language intermediates everyone!")
TRUTH = "Truth beyond frontiers remains, but amazingly, falsities stay constant, existing greater."
EN = bk.SCRABBLE["en"]


def run(text, **inputs):
    inputs["text"] = text
    return Plugin().execute(inputs)


def values(text):
    return bk.program_values(text, EN)


def test_reference_examples():
    assert bk.run(values(HELLO))[:2] == ("Hello, world!\n", None)
    assert bk.run(values(HI))[0] == "Hi"
    assert bk.run(values("Hello, aunts! Around, around, swim!"), "A")[0] == "H"
    # « & » compte pour un mot de valeur 0 : sans lui, les sauts de ce programme tombent à côté.
    assert bk.run(values(ALPHABET))[0] == "".join(chr(c) for c in range(32, 127))
    assert bk.run(values(TRUTH), "0")[0] == "0"
    assert bk.run(values(TRUTH), "1", max_steps=500)[0].startswith("1111")
    assert run(HELLO)["results"][0]["text_output"] == "Hello, world!\n"


def test_word_values():
    assert bk.word_value("jazzier", EN) == 32 and bk.word_value("floccinaucinihilipilification", EN) == 48
    assert bk.word_value("pneumonoultramicroscopicsilicovolcanoconiosis", EN) == 68
    assert bk.word_value("&", EN) == 0
    assert bk.word_value("kayak", bk.SCRABBLE["fr"]) == 10 + 1 + 10 + 1 + 10   # K Y à 10 en français
    assert bk.word_value("Bär", bk.SCRABBLE["de"]) == 3 + 6 + 1                # Ä a sa propre valeur
    assert bk.word_value("été", bk.SCRABBLE["fr"]) == 3                        # accents ignorés


def test_numeric_form_and_mod_256():
    assert bk.run(bk.program_values("5 72 5 105 11 9 9 17", EN))[0] == "Hi"
    assert bk.run([5, 1, 5, 2, 10, 9, 17])[0] == chr(255)                      # 1 - 2 = 255 (octet)


def test_generator_in_three_languages():
    text = "Rendez-vous au vieux chêne : N 48° 51.123"
    for language in ("en", "fr", "de"):
        result = run(text, mode="encode", scrabble=language)
        assert result["status"] == "ok", language
        program = result["results"][0]["text_output"]
        assert all(word.strip(".").isalpha() for word in program.split())
        assert run(program, scrabble=language)["results"][0]["text_output"] == text


def test_errors():
    assert run("Bonjour")["status"] == "error"
    assert run("x", scrabble="xx")["status"] == "error"
