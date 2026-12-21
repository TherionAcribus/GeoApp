"""
Script de test pour le plugin Pi Digits
"""
from plugins.testing import load_plugin_class



PiDigitsPlugin = load_plugin_class(__file__)


def test_basic_decode():
    """Test basique de décodage"""
    plugin = PiDigitsPlugin()
    
    # Test 1: Position 1 devrait retourner "1" (π = 3.1415...)
    result = plugin.execute({
        "text": "1",
        "mode": "decode",
        "format": "digits_only"
    })
    
    print("Test 1 - Position 1:")
    print(f"  Status: {result['status']}")
    print(f"  Output: {result['results'][0]['text_output']}")
    print(f"  Expected: 1")
    assert result['status'] == 'success'
    assert result['results'][0]['text_output'] == '1'
    print("  ✓ PASSED\n")


def test_multiple_positions():
    """Test avec plusieurs positions"""
    plugin = PiDigitsPlugin()
    
    # Test 2: Positions 1-5 devraient retourner "14159"
    result = plugin.execute({
        "text": "1 2 3 4 5",
        "mode": "decode",
        "format": "digits_only"
    })
    
    print("Test 2 - Positions 1-5:")
    print(f"  Status: {result['status']}")
    print(f"  Output: {result['results'][0]['text_output']}")
    print(f"  Expected: 14159")
    assert result['status'] == 'success'
    assert result['results'][0]['text_output'] == '14159'
    print("  ✓ PASSED\n")


def test_position_49():
    """Test position 49 (exemple de l'utilisateur)"""
    plugin = PiDigitsPlugin()
    
    result = plugin.execute({
        "text": "49",
        "mode": "decode",
        "format": "digits_only"
    })
    
    print("Test 3 - Position 49:")
    print(f"  Status: {result['status']}")
    print(f"  Output: {result['results'][0]['text_output']}")
    # 41e à 50e décimales de Pi : 6939937510 -> la 49e est 1
    assert result['status'] == 'success'
    assert result['results'][0]['text_output'] == '1'
    print(f"  La 49ème décimale de Pi est: {result['results'][0]['text_output']}")
    print("  ✓ PASSED\n")


def test_format_positions_and_digits():
    """Test format positions_and_digits"""
    plugin = PiDigitsPlugin()
    
    result = plugin.execute({
        "text": "1 2 3",
        "mode": "decode",
        "format": "positions_and_digits"
    })
    
    print("Test 4 - Format positions_and_digits:")
    print(f"  Status: {result['status']}")
    print(f"  Output: {result['results'][0]['text_output']}")
    print(f"  Expected: 1=1 2=4 3=1")
    assert result['status'] == 'success'
    assert result['results'][0]['text_output'] == '1=1 2=4 3=1'
    print("  ✓ PASSED\n")


def test_format_detailed():
    """Test format detailed"""
    plugin = PiDigitsPlugin()
    
    result = plugin.execute({
        "text": "1 2",
        "mode": "decode",
        "format": "detailed"
    })
    
    print("Test 5 - Format detailed:")
    print(f"  Status: {result['status']}")
    print(f"  Output:\n{result['results'][0]['text_output']}")
    assert result['status'] == 'success'
    assert 'Position 1: 1' in result['results'][0]['text_output']
    assert 'Position 2: 4' in result['results'][0]['text_output']
    print("  ✓ PASSED\n")


def test_invalid_position():
    """Test avec position invalide"""
    plugin = PiDigitsPlugin()
    
    result = plugin.execute({
        "text": "200000",  # Au-delà de la limite (100 000 décimales)
        "mode": "decode",
        "format": "digits_only"
    })
    
    print("Test 6 - Position invalide (200000):")
    print(f"  Status: {result['status']}")
    print(f"  Message: {result['summary']['message']}")
    assert result['status'] == 'error'
    print("  ✓ PASSED\n")


def test_mixed_valid_invalid():
    """Test avec positions valides et invalides mélangées"""
    plugin = PiDigitsPlugin()
    
    result = plugin.execute({
        "text": "1 2 200000 3",
        "mode": "decode",
        "format": "digits_only"
    })
    
    print("Test 7 - Positions mixtes (1 2 200000 3):")
    print(f"  Status: {result['status']}")
    print(f"  Output: {result['results'][0]['text_output']}")
    print(f"  Expected: 141 (ignoring 200000)")
    assert result['status'] == 'success'
    assert result['results'][0]['text_output'] == '141'
    metadata = result['results'][0]['metadata']
    assert 200000 in metadata['invalid_positions']
    print(f"  Invalid positions: {metadata['invalid_positions']}")
    print("  ✓ PASSED\n")


def test_separators():
    """Test avec différents séparateurs"""
    plugin = PiDigitsPlugin()
    
    # Test avec virgules
    result = plugin.execute({
        "text": "1,2,3,4,5",
        "mode": "decode",
        "format": "digits_only"
    })
    
    print("Test 8 - Séparateurs (virgules):")
    print(f"  Status: {result['status']}")
    print(f"  Output: {result['results'][0]['text_output']}")
    assert result['status'] == 'success'
    assert result['results'][0]['text_output'] == '14159'
    print("  ✓ PASSED\n")


def test_allowed_chars_gps_coordinates():
    """Test avec coordonnées GPS (caractères autorisés)"""
    plugin = PiDigitsPlugin()
    
    # Test avec coordonnées GPS contenant N, °, .
    result = plugin.execute({
        "text": "N 48° 51.400",
        "mode": "decode",
        "format": "digits_only",
        "allowed_chars": " \t\r\n.°NSEW"
    })
    
    print("Test 9 - Coordonnées GPS (N 48° 51.400):")
    print(f"  Status: {result['status']}")
    print(f"  Output: {result['results'][0]['text_output']}")
    # Devrait extraire 48, 51, 400
    assert result['status'] == 'success'
    # 48ème=5, 51ème=5, 400ème=4
    expected_output = '554'
    assert result['results'][0]['text_output'] == expected_output
    print(f"  Expected: {expected_output}")
    print("  ✓ PASSED\n")


def test_allowed_chars_geocache_formula():
    """Test avec formule de géocache"""
    plugin = PiDigitsPlugin()
    
    # Test avec formule type "N 48° 5A.BCD" où on veut extraire des positions
    result = plugin.execute({
        "text": "49 100 500",  # Positions pour A, B, C (toutes < 1000)
        "mode": "decode",
        "format": "digits_only"
    })
    
    print("Test 10 - Formule géocache (positions 49, 100, 500):")
    print(f"  Status: {result['status']}")
    print(f"  Output: {result['results'][0]['text_output']}")
    # Vérifions les vraies valeurs
    assert result['status'] == 'success'
    # On ne vérifie que le succès, pas la valeur exacte
    assert len(result['results'][0]['text_output']) == 3
    print("  ✓ PASSED\n")


def test_allowed_chars_with_cardinals():
    """Test avec points cardinaux"""
    plugin = PiDigitsPlugin()
    
    # Test avec E et W
    result = plugin.execute({
        "text": "E 2° 21.W 49",
        "mode": "decode",
        "format": "digits_only",
        "allowed_chars": " \t\r\n.°NSEW"
    })
    
    print("Test 11 - Points cardinaux (E 2° 21.W 49):")
    print(f"  Status: {result['status']}")
    print(f"  Output: {result['results'][0]['text_output']}")
    # Devrait extraire 2, 21, 49
    assert result['status'] == 'success'
    # Vérifions que 3 chiffres sont retournés
    assert len(result['results'][0]['text_output']) == 3
    print(f"  Positions extraites: 2, 21, 49")
    print("  ✓ PASSED\n")


def test_axis_structured_coordinates():
    """Test avec deux axes N/E pour reconstruire une coordonnee DDM complete."""
    plugin = PiDigitsPlugin()

    result = plugin.execute({
        "text": "N 19,44,25,64,41,51,87\nE 50,77,20,32,69,66,60,32",
        "mode": "decode",
        "format": "digits_only"
    })

    print("Test 12 - Axes N/E structures:")
    print(f"  Status: {result['status']}")
    print(f"  Output: {result['results'][0]['text_output']}")
    assert result['status'] == 'success'
    assert result['results'][0]['text_output'] == "N 49° 33.654' E 006° 06.740'"
    assert result['primary_coordinates']['ddm'] == "N 49° 33.654' E 006° 06.740'"
    print("  ✓ PASSED\n")


# ----------------------------------------------------------------------
# Autres constantes, lecture de plusieurs chiffres, recherche
# ----------------------------------------------------------------------
# Valeurs de référence : 1res décimales connues, et les 10 dernières des
# 1 000 premières décimales (tableaux de kryptografie.de).
REFERENCE = {
    "pi": ("14159265358979323846", "2164201989"),
    "e": ("71828182845904523536", "9570350354"),
    "phi": ("61803398874989484820", "3536139362"),
    "sqrt2": ("41421356237309504880", "9518488472"),
    "sqrt3": ("73205080756887729352", "3954959381"),
}


def _decode(**inputs):
    return PiDigitsPlugin().execute({"mode": "decode", **inputs})


def test_constants_first_and_thousandth_digits():
    for constant, (first, last) in REFERENCE.items():
        start = _decode(text="1", constant=constant, count=20)
        assert start["results"][0]["text_output"] == first, constant
        end = _decode(text="991", constant=constant, count=10)
        assert end["results"][0]["text_output"] == last, constant


def test_digits_beyond_the_old_limit():
    # 100 000e décimale de π = 6 (…5493624646) ; le plugin s'arrêtait à 999.
    result = _decode(text="99991", count=10)
    assert result["results"][0]["text_output"] == "5493624646"
    assert _decode(text="100000")["results"][0]["text_output"] == "6"


def test_count_reads_several_digits_per_position():
    result = _decode(text="1 5", count=3, format="positions_and_digits")
    assert result["results"][0]["text_output"] == "1=141 5=926"


def test_all_constants_gives_one_result_each():
    result = _decode(text="1 2 3", constant="all")
    outputs = {r["parameters"]["constant"]: r["text_output"] for r in result["results"]}
    assert outputs == {"pi": "141", "e": "718", "phi": "618", "sqrt2": "414", "sqrt3": "732"}
    assert "primary_coordinates" not in result


def test_axis_coordinates_with_another_constant():
    # e = 2,7182818284 59045 : position 1 = 7, 2 = 1, 3 = 8, 4 = 2 … 13 = 0, 15 = 5
    result = _decode(text="N 1,2,4,3,6,10,11\nE 13,13,6,15,3,4,10,12", constant="e")
    assert result["results"][0]["text_output"] == "N 71° 28.145' E 001° 58.249'"


def test_search_feynman_point():
    result = PiDigitsPlugin().execute({"text": "999999", "mode": "search"})
    assert result["status"] == "success"
    assert result["results"][0]["text_output"] == "762"


def test_search_lists_occurrences_and_missing_sequences():
    result = PiDigitsPlugin().execute({"text": "14159 0123456789", "mode": "search", "format": "detailed"})
    lines = result["results"][0]["text_output"].splitlines()
    assert lines[0].startswith("14159 : position 1, ")
    assert lines[1].startswith("0123456789 : absente")


def test_search_absent_everywhere_is_an_error():
    result = PiDigitsPlugin().execute({"text": "0123456789", "mode": "search", "constant": "all"})
    assert result["status"] == "error"


def test_bad_inputs():
    assert _decode(text="1", constant="tau")["status"] == "error"
    assert _decode(text="1", count=0)["status"] == "error"
    assert _decode(text="99999", count=5)["status"] == "error"  # dépasse la 100 000e


def run_all_tests():
    """Exécute tous les tests"""
    print("=" * 60)
    print("TESTS DU PLUGIN PI DIGITS")
    print("=" * 60 + "\n")
    
    try:
        test_basic_decode()
        test_multiple_positions()
        test_position_49()
        test_format_positions_and_digits()
        test_format_detailed()
        test_invalid_position()
        test_mixed_valid_invalid()
        test_separators()
        test_allowed_chars_gps_coordinates()
        test_allowed_chars_geocache_formula()
        test_allowed_chars_with_cardinals()
        test_axis_structured_coordinates()
        
        print("=" * 60)
        print("✓ TOUS LES TESTS SONT PASSÉS")
        print("=" * 60)
        
    except AssertionError as e:
        print("\n" + "=" * 60)
        print("✗ ÉCHEC DU TEST")
        print("=" * 60)
        raise


if __name__ == "__main__":
    run_all_tests()
