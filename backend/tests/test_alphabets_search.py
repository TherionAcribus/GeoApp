"""
Tests unitaires du moteur de recherche des alphabets.
"""

from gc_backend.blueprints.alphabets import expand_search_terms, search_alphabets


def test_expand_search_terms_normalizes_accents_and_adds_synonyms():
    terms = expand_search_terms('Télégraphe')

    assert terms[0] == 'telegraphe'
    assert 'morse' in terms
    assert 'communication' in terms


def test_expand_search_terms_excludes_stop_words():
    terms = expand_search_terms('code de la marine')

    # Le terme principal (requête complète normalisée) est toujours conservé.
    assert terms[0] == 'code de la marine'
    # Les stop words ne deviennent pas des termes de sous-chaîne libres
    # (ils matcheraient presque tous les alphabets).
    assert 'de' not in terms
    assert 'la' not in terms
    # Les mots significatifs de >= 3 caractères restent des termes individuels.
    assert 'code' in terms
    assert 'marine' in terms


def test_expand_search_terms_excludes_short_words():
    # « es » n'est pas un stop word mais fait moins de 3 caractères : il ne
    # doit pas devenir un terme individuel (bruit de sous-chaîne trop fort).
    terms = expand_search_terms('espace es vital')

    assert 'es' not in terms
    assert 'espace' in terms
    assert 'vital' in terms


def test_expand_search_terms_only_stop_words_keeps_primary_term():
    # Requête composée uniquement de stop words : aucun terme individuel,
    # mais la requête complète reste cherchée comme sous-chaîne exacte.
    terms = expand_search_terms('de la')

    assert terms == ['de la']


def test_search_code_de_la_marine_ranks_maritime_first():
    # Cas réel de bruit avant le filtrage : « de » et « la » matchaient en
    # sous-chaîne des alphabets sans rapport (ex. « signal » contient « la »...).
    alphabets = [
        {
            'id': 'drapeaux_maritimes',
            'name': 'Signaux Maritimes',
            'description': 'Code de signaux navals pour la marine',
            'tags': ['maritime', 'signaux']
        },
        {
            'id': 'chappe',
            'name': 'Télégraphe Chappe',
            # « modele » contient « de » en sous-chaîne : avant le filtrage des
            # stop words, cet alphabet sans rapport scorait sur « de »/« la ».
            'description': 'Un modele de transmission visuelle',
            'tags': ['transmission']
        },
    ]

    results = search_alphabets('code de la marine', [dict(item) for item in alphabets], True, True, False)

    assert results[0]['id'] == 'drapeaux_maritimes'
    # « chappe » ne doit pas scorer : ses seules intersections avec la requête
    # sont des sous-chaînes de stop words (« de » dans « modele »).
    assert all(item['id'] != 'chappe' for item in results)


def test_search_alphabets_matches_geocaching_synonyms():
    alphabets = [
        {
            'id': 'drapeaux_maritimes',
            'name': 'Drapeaux Maritimes',
            'description': 'Alphabet de signaux navals',
            'tags': ['maritime', 'drapeaux']
        },
        {
            'id': 'pigpen',
            'name': 'Pig Pen',
            'description': 'Alphabet maconnique',
            'tags': ['symboles']
        },
        {
            'id': 'fremen',
            'name': 'Fremen',
            'description': 'Alphabet de fiction',
            'tags': ['fiction']
        }
    ]

    marine_results = search_alphabets('marin', [dict(item) for item in alphabets], True, True, False)
    assert marine_results[0]['id'] == 'drapeaux_maritimes'
    assert 'search_score' in marine_results[0]
    assert any('synonyme:' in match for match in marine_results[0]['search_matches'])

    pigpen_results = search_alphabets('cochon', [dict(item) for item in alphabets], True, True, False)
    assert pigpen_results[0]['id'] == 'pigpen'

    alien_results = search_alphabets('alien', [dict(item) for item in alphabets], True, True, False)
    assert alien_results[0]['id'] == 'fremen'


def test_search_alphabets_keeps_relevance_order():
    alphabets = [
        {
            'id': 'semaphore',
            'name': 'Semaphore',
            'description': 'Signaux avec drapeaux',
            'tags': ['signalisation']
        },
        {
            'id': 'drapeaux_maritimes',
            'name': 'Drapeaux Maritimes',
            'description': 'Drapeaux Maritimes',
            'tags': ['maritime', 'drapeaux']
        }
    ]

    results = search_alphabets('drapeau', [dict(item) for item in alphabets], True, True, False)

    assert [item['id'] for item in results] == ['drapeaux_maritimes', 'semaphore']
    assert results[0]['search_score'] > results[1]['search_score']
