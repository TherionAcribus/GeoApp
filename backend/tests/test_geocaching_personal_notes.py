from gc_backend.services.geocaching_personal_notes import GeocachingPersonalNotesClient


class _FakeResponse:
    status_code = 200

    def __init__(self, text: str) -> None:
        self.text = text

    def raise_for_status(self) -> None:
        return None


class _FakeSession:
    def __init__(self, html: str) -> None:
        self.html = html

    def get(self, url: str, headers=None, timeout=None) -> _FakeResponse:
        return _FakeResponse(self.html)


def _extract_note(html: str):
    client = GeocachingPersonalNotesClient(session=_FakeSession(html))
    return client.get_personal_note('GCXXX')


def test_personal_note_preserves_br_line_breaks():
    html = (
        '<html><body>'
        '<div id="srOnlyCacheNote">Ligne 1<br>Ligne 2<br/>Ligne 3</div>'
        '</body></html>'
    )
    assert _extract_note(html) == 'Ligne 1\nLigne 2\nLigne 3'


def test_personal_note_preserves_paragraph_breaks():
    html = (
        '<html><body>'
        '<div id="srOnlyCacheNote"><p>Para 1</p><p>Para 2</p></div>'
        '</body></html>'
    )
    assert _extract_note(html) == 'Para 1\n\nPara 2'


def test_personal_note_collapses_inline_whitespace_but_keeps_newlines():
    html = (
        '<html><body>'
        '<div id="srOnlyCacheNote">Mot   1\tMot   2<br>  Ligne   suivante  </div>'
        '</body></html>'
    )
    assert _extract_note(html) == 'Mot 1 Mot 2\nLigne suivante'


def test_personal_note_decodes_html_entities():
    html = (
        '<html><body>'
        '<div id="srOnlyCacheNote">A &amp; B &lt;tag&gt; &quot;q&quot; &#39;s&#39;</div>'
        '</body></html>'
    )
    assert _extract_note(html) == 'A & B <tag> "q" \'s\''


def test_personal_note_collapses_excess_blank_lines():
    html = (
        '<html><body>'
        '<div id="srOnlyCacheNote">A<br><br><br><br>B</div>'
        '</body></html>'
    )
    assert _extract_note(html) == 'A\n\nB'


def test_personal_note_returns_none_when_absent():
    html = '<html><body><div>rien ici</div></body></html>'
    assert _extract_note(html) is None


def test_personal_note_raises_on_network_error():
    import pytest
    import requests

    from gc_backend.services.geocaching_personal_notes import PersonalNoteFetchError

    class _OfflineSession:
        def get(self, url, headers=None, timeout=None):
            raise requests.ConnectionError('offline')

    client = GeocachingPersonalNotesClient(session=_OfflineSession())
    with pytest.raises(PersonalNoteFetchError):
        client.get_personal_note('GCXXX')


def test_personal_note_raises_on_404():
    import pytest

    from gc_backend.services.geocaching_personal_notes import PersonalNoteFetchError

    class _NotFoundResponse(_FakeResponse):
        status_code = 404

    class _NotFoundSession:
        def get(self, url, headers=None, timeout=None):
            return _NotFoundResponse('<html></html>')

    client = GeocachingPersonalNotesClient(session=_NotFoundSession())
    with pytest.raises(PersonalNoteFetchError):
        client.get_personal_note('GCXXX')


def _make_post_session(status_code: int, body: str, content_type: str = 'application/json'):
    """Session factice pour tester update_personal_note : enregistre les
    kwargs du POST et répond ce qu'on lui a demandé. Le userToken est fourni
    en court-circuitant GeocachingLogsClient."""

    class _Resp:
        def __init__(self):
            self.status_code = status_code
            self.text = body
            self.headers = {'Content-Type': content_type, 'Location': 'https://www.geocaching.com/account/signin'}

        def json(self):
            import json as _json
            return _json.loads(self.text)

    class _Session:
        def __init__(self):
            self.post_kwargs = None
            self.headers = {}

        def post(self, url, json=None, headers=None, timeout=None, **kwargs):
            self.post_kwargs = {'url': url, 'json': json, 'kwargs': kwargs}
            return _Resp()

    return _Session()


def _push_client(session, monkeypatch):
    import gc_backend.services.geocaching_personal_notes as mod

    client = GeocachingPersonalNotesClient(session=session)
    monkeypatch.setattr(client, '_get_user_token', lambda gc_code: 'TOKEN')
    return client


def test_update_note_returns_result_dict(monkeypatch):
    session = _make_post_session(200, '{"d": null}')
    client = _push_client(session, monkeypatch)
    result = client.update_personal_note('GCXXX', 'ma note')
    assert isinstance(result, dict)
    assert result['ok'] is True


def test_update_note_redirect_is_failure(monkeypatch):
    """Une redirection (session expirée → page de login) ne doit pas compter
    comme un succès, et les redirections ne doivent pas être suivies."""
    session = _make_post_session(302, '')
    client = _push_client(session, monkeypatch)
    result = client.update_personal_note('GCXXX', 'ma note')
    assert result['ok'] is False
    assert session.post_kwargs['kwargs'].get('allow_redirects') is False


def test_update_note_html_response_is_failure(monkeypatch):
    """HTTP 200 avec une page HTML (login ou erreur ASP.NET) : la note n'a
    pas été enregistrée malgré le statut."""
    session = _make_post_session(200, '<html><body><h1>Sign in</h1></body></html>', content_type='text/html')
    client = _push_client(session, monkeypatch)
    result = client.update_personal_note('GCXXX', 'ma note')
    assert result['ok'] is False


def test_update_note_network_error_is_failure(monkeypatch):
    import requests as _req

    class _OfflineSession:
        headers = {}

        def post(self, *a, **k):
            raise _req.ConnectionError('offline')

    client = _push_client(_OfflineSession(), monkeypatch)
    result = client.update_personal_note('GCXXX', 'ma note')
    assert result['ok'] is False


def test_personal_note_decodes_extended_entities():
    """Au-delà des six entités de base : &eacute; &#233; &ccedil; &egrave;
    doivent être décodées — les notes françaises en sont pleines."""
    html = (
        '<html><body>'
        '<div id="srOnlyCacheNote">For&ecirc;t de Broc&eacute;liande &#233;t&eacute; &#199a</div>'
        '</body></html>'
    )
    assert _extract_note(html) == 'Forêt de Brocéliande été Ça'


def test_personal_note_entity_decoding_is_single_pass():
    """`&amp;lt;` doit donner le texte `&lt;` (l'utilisateur avait écrit
    littéralement « &lt; »), pas `<`."""
    html = (
        '<html><body>'
        '<div id="srOnlyCacheNote">&amp;lt;indice&amp;gt;</div>'
        '</body></html>'
    )
    assert _extract_note(html) == '&lt;indice&gt;'


def test_personal_note_nbsp_collapses_like_space():
    html = (
        '<html><body>'
        '<div id="srOnlyCacheNote">Mot&nbsp;&nbsp;&nbsp;suivant</div>'
        '</body></html>'
    )
    assert _extract_note(html) == 'Mot suivant'


def test_personal_note_json_fallback_preserves_accents():
    """Le repli JSON ne doit pas passer par unicode_escape, qui interprète
    les octets UTF-8 comme du latin-1 et transforme « é » en « Ã© »."""
    html = (
        '<html><body><script>'
        r'window.data = {"cacheNote": "Coordonn\u00e9es \u00e0 v\u00e9rifier : pr\u00e8s du h\u00eatre"};'
        '</script></body></html>'
    )
    assert _extract_note(html) == 'Coordonnées à vérifier : près du hêtre'


def test_personal_note_json_fallback_preserves_utf8_accents():
    """Cas plus courant : les accents sont déjà en clair (UTF-8) dans la
    chaîne JSON, sans échappement — ils doivent survivre aussi."""
    html = (
        '<html><body><script>'
        'window.data = {"cacheNote": "Forêt : hêtre centenaire, allée principale"};'
        '</script></body></html>'
    )
    result = _extract_note(html)
    assert result == 'Forêt : hêtre centenaire, allée principale'
