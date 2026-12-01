"""
Tests de robustesse du blueprint alphabets :

- un alphabet.json invalide ne doit pas faire échouer toute la liste ;
- la route /font valide le répertoire puis la configuration sans KeyError ;
- les caches README / images s'invalident automatiquement sur le mtime,
  sans passer par POST /api/alphabets/discover.
"""

import json
import os

import pytest
from flask import Flask

from gc_backend.blueprints import alphabets as alphabets_module
from gc_backend.blueprints.alphabets import (
    alphabets_bp,
    invalidate_alphabets_cache,
    list_alphabet_image_files,
    load_alphabet_readme,
)


def _write_config(base_dir, alphabet_id, config):
    directory = os.path.join(base_dir, alphabet_id)
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, 'alphabet.json'), 'w', encoding='utf-8') as handle:
        json.dump(config, handle)
    return directory


def _font_config(name):
    return {
        'name': name,
        'description': f'Description {name}',
        'type': 'alphabet',
        'alphabetConfig': {
            'type': 'font',
            'fontFile': 'fonts/x.ttf',
            'hasUpperCase': False,
            'characters': {'letters': 'all', 'numbers': []}
        }
    }


@pytest.fixture
def alphabet_env(tmp_path):
    base_dir = tmp_path / 'alphabets'
    base_dir.mkdir()

    flask_app = Flask(__name__)
    flask_app.config['TESTING'] = True
    flask_app.config['ALPHABETS_DIR'] = str(base_dir)
    flask_app.register_blueprint(alphabets_bp)

    invalidate_alphabets_cache()
    list_alphabet_image_files.cache_clear()
    load_alphabet_readme.cache_clear()
    yield flask_app, str(base_dir)
    invalidate_alphabets_cache()
    list_alphabet_image_files.cache_clear()
    load_alphabet_readme.cache_clear()


# ============================================================================
# alphabet.json invalide
# ============================================================================

def test_list_tolerates_invalid_alphabet_json(alphabet_env):
    flask_app, base_dir = alphabet_env
    _write_config(base_dir, 'valid', _font_config('Valid'))

    broken_dir = os.path.join(base_dir, 'broken')
    os.makedirs(broken_dir)
    with open(os.path.join(broken_dir, 'alphabet.json'), 'w', encoding='utf-8') as handle:
        handle.write('{ invalid json ,,, ')

    client = flask_app.test_client()
    response = client.get('/api/alphabets')

    # La liste entière ne doit pas partir en 500 : l'alphabet fautif est ignoré.
    assert response.status_code == 200
    ids = [item['id'] for item in response.get_json()]
    assert ids == ['valid']


def test_list_tolerates_non_object_alphabet_json(alphabet_env):
    flask_app, base_dir = alphabet_env
    _write_config(base_dir, 'valid', _font_config('Valid'))

    weird_dir = os.path.join(base_dir, 'weird')
    os.makedirs(weird_dir)
    with open(os.path.join(weird_dir, 'alphabet.json'), 'w', encoding='utf-8') as handle:
        json.dump(['a', 'list', 'not', 'a', 'dict'], handle)

    client = flask_app.test_client()
    response = client.get('/api/alphabets')

    assert response.status_code == 200
    assert [item['id'] for item in response.get_json()] == ['valid']


def test_detail_route_returns_clean_error_for_invalid_json(alphabet_env):
    flask_app, base_dir = alphabet_env

    broken_dir = os.path.join(base_dir, 'broken')
    os.makedirs(broken_dir)
    with open(os.path.join(broken_dir, 'alphabet.json'), 'w', encoding='utf-8') as handle:
        handle.write('{ invalid json ,,, ')

    client = flask_app.test_client()
    response = client.get('/api/alphabets/broken')

    # Erreur propre (pas de stacktrace brute / pas de crash JSONDecodeError).
    assert response.status_code in (404, 500)
    assert response.is_json
    assert 'error' in response.get_json()


# ============================================================================
# Route /font : ordre de validation et fontFile absent
# ============================================================================

def test_font_route_handles_missing_font_file_key(alphabet_env):
    flask_app, base_dir = alphabet_env

    config = _font_config('NoFontFile')
    del config['alphabetConfig']['fontFile']
    _write_config(base_dir, 'nofontfile', config)

    client = flask_app.test_client()
    response = client.get('/api/alphabets/nofontfile/font')

    # Avant le correctif, config['alphabetConfig']['fontFile'] levait KeyError
    # (500 brute). On attend une erreur propre en JSON.
    assert response.status_code in (400, 404)
    assert response.is_json
    assert 'error' in response.get_json()


def test_font_route_rejects_unknown_alphabet_before_config(alphabet_env):
    flask_app, _base_dir = alphabet_env

    client = flask_app.test_client()
    response = client.get('/api/alphabets/does-not-exist/font')

    assert response.status_code == 404
    assert response.is_json


def test_font_route_rejects_non_font_alphabet(alphabet_env):
    flask_app, base_dir = alphabet_env

    config = _font_config('Images')
    config['alphabetConfig']['type'] = 'images'
    config['alphabetConfig']['imageDir'] = 'images'
    directory = _write_config(base_dir, 'imagedemo', config)
    os.makedirs(os.path.join(directory, 'images'), exist_ok=True)

    client = flask_app.test_client()
    response = client.get('/api/alphabets/imagedemo/font')

    assert response.status_code == 404
    assert 'error' in response.get_json()


# ============================================================================
# Invalidation automatique des caches README / images sur le mtime
# ============================================================================

def test_readme_cache_invalidated_on_mtime_change(alphabet_env):
    flask_app, base_dir = alphabet_env
    directory = _write_config(base_dir, 'demo', _font_config('Demo'))

    readme_path = os.path.join(directory, 'README.md')
    with open(readme_path, 'w', encoding='utf-8') as handle:
        handle.write('version initiale')

    with flask_app.app_context():
        first = load_alphabet_readme('demo')
        assert first == 'version initiale'

        # Modifier le contenu ET le mtime : le cache doit être invalidé sans
        # passer par POST /api/alphabets/discover.
        with open(readme_path, 'w', encoding='utf-8') as handle:
            handle.write('version modifiee')
        stat = os.stat(readme_path)
        os.utime(readme_path, (stat.st_atime + 10, stat.st_mtime + 10))

        second = load_alphabet_readme('demo')

    assert second == 'version modifiee'


def test_readme_cache_detects_readme_creation(alphabet_env):
    flask_app, base_dir = alphabet_env
    directory = _write_config(base_dir, 'demo', _font_config('Demo'))

    with flask_app.app_context():
        assert load_alphabet_readme('demo') == ''

        readme_path = os.path.join(directory, 'README.md')
        with open(readme_path, 'w', encoding='utf-8') as handle:
            handle.write('readme ajoute apres coup')

        assert load_alphabet_readme('demo') == 'readme ajoute apres coup'


def test_readme_content_cached_when_unchanged(alphabet_env):
    flask_app, base_dir = alphabet_env
    directory = _write_config(base_dir, 'demo', _font_config('Demo'))
    readme_path = os.path.join(directory, 'README.md')
    with open(readme_path, 'w', encoding='utf-8') as handle:
        handle.write('contenu stable')
    original_stat = os.stat(readme_path)

    with flask_app.app_context():
        first = load_alphabet_readme('demo')
        # Écraser le contenu en restaurant le mtime d'origine : le cache reste
        # valide, ce qui prouve qu'aucune relecture disque n'a lieu.
        with open(readme_path, 'w', encoding='utf-8') as handle:
            handle.write('contenu ecrase')
        os.utime(readme_path, (original_stat.st_atime, original_stat.st_mtime))

        assert load_alphabet_readme('demo') == first


def test_image_files_cache_invalidated_when_image_added(alphabet_env):
    flask_app, base_dir = alphabet_env

    config = _font_config('Images')
    config['alphabetConfig']['type'] = 'images'
    config['alphabetConfig']['imageDir'] = 'images'
    directory = _write_config(base_dir, 'imagedemo', config)
    images_dir = os.path.join(directory, 'images')
    os.makedirs(images_dir)
    with open(os.path.join(images_dir, 'a.png'), 'wb') as handle:
        handle.write(b'png-a')

    with flask_app.app_context():
        first = list_alphabet_image_files('imagedemo', 'images')
        assert first == ('a.png',)

        # Ajouter une image : le mtime du dossier change, le cache doit être
        # invalidé sans passer par POST /api/alphabets/discover.
        with open(os.path.join(images_dir, 'b.png'), 'wb') as handle:
            handle.write(b'png-b')
        stat = os.stat(images_dir)
        os.utime(images_dir, (stat.st_atime + 10, stat.st_mtime + 10))

        second = list_alphabet_image_files('imagedemo', 'images')

    assert second == ('a.png', 'b.png')


def test_image_files_cache_hit_when_unchanged(alphabet_env):
    flask_app, base_dir = alphabet_env

    config = _font_config('Images')
    config['alphabetConfig']['type'] = 'images'
    config['alphabetConfig']['imageDir'] = 'images'
    directory = _write_config(base_dir, 'imagedemo', config)
    images_dir = os.path.join(directory, 'images')
    os.makedirs(images_dir)
    with open(os.path.join(images_dir, 'a.png'), 'wb') as handle:
        handle.write(b'png-a')

    with flask_app.app_context():
        first = list_alphabet_image_files('imagedemo', 'images')
        # Sans changement du dossier, l'objet retourné est le même (cache hit,
        # aucun re-listage disque).
        second = list_alphabet_image_files('imagedemo', 'images')

    assert first is second
