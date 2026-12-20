from __future__ import annotations

import json
import logging
import socket
import threading
from datetime import date as date_type
from datetime import datetime, time
from time import monotonic
from typing import Any, Iterator, Optional
from weakref import WeakKeyDictionary

import requests
import urllib3.exceptions

from .geocaching_auth import GEOAPP_USER_AGENT, get_auth_service

logger = logging.getLogger(__name__)

WEBSITE_URL = 'https://www.geocaching.com'

# Depuis juin 2026, Geocaching.com a retiré l'ancien endpoint REST
# POST /api/live/v1/logs/{GC_CODE}/geocacheLog au profit d'un endpoint tRPC "batch".
# Cf. c:geo 2026.06.19 (commit a7e42d3 "rel to #18249: fix changed GC Log API").
TRPC_CREATE_GEOCACHE_LOG_URL = f'{WEBSITE_URL}/api/live/v1/trpc/web.logs.createGeocacheLog'
LEGACY_CREATE_GEOCACHE_LOG_URL = f'{WEBSITE_URL}/api/live/v1/logs/{{gc_code}}/geocacheLog'
# Log d'un trackable seul (découvert, retiré, pris, note…), cf. c:geo GCLogAPI.createLogTrackable.
TRPC_CREATE_TRACKABLE_LOG_URL = f'{WEBSITE_URL}/api/live/v1/trpc/web.logs.createTrackableLog'

#: Types de log trackable qui exigent la cache où se trouve le TB (« Retiré de la cache »).
TRACKABLE_LOG_TYPES_NEEDING_GEOCACHE = frozenset({13})


class LogSubmitNetworkError(RuntimeError):
    """
    Échec réseau sur un POST de log : `outcome` qualifie où ça a coupé.

    - ``network_failed_before_response`` : la requête n'a sans doute jamais atteint
      le serveur (connexion) — le log n'existe pas, réessayer est sans risque ;
    - ``unknown_remote_outcome`` : la requête a pu être traitée (timeout en lecture,
      coupure après envoi…) — jamais de réessaie automatique, le log existe
      peut-être déjà.
    """

    def __init__(self, message: str, *, outcome: str) -> None:
        super().__init__(message)
        self.outcome = outcome


def _iter_error_chain(exc: BaseException) -> Iterator[BaseException]:
    """
    Déroule une exception et tout ce qu'elle embarque.

    requests emballe l'erreur urllib3 dans ses args et urllib3 la sienne dans
    l'attribut ``reason`` de `MaxRetryError` (pas dans ses args) : il faut
    inspecter les deux, plus les causes/contextes classiques.
    """
    seen: set[int] = set()
    stack: list[BaseException] = [exc]
    while stack:
        current = stack.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        yield current
        nested: list[Any] = [current.__cause__, current.__context__, getattr(current, 'reason', None)]
        nested.extend(current.args)
        stack.extend(item for item in nested if isinstance(item, BaseException))


def connection_failed_before_send(exc: BaseException) -> bool:
    """
    Vrai si la preuve existe que la requête n'a jamais quitté la machine.

    requests remonte ``ConnectionError`` pour deux familles bien distinctes :

    - l'établissement de la connexion a échoué (DNS, refus, timeout de
      connexion) : urllib3 le signale en `NewConnectionError` /
      `ConnectTimeoutError` — aucun octet de la requête n'est parti,
      réessayer est sans risque ;
    - la connexion, une fois établie, s'est cassée (reset, « Remote end
      closed connection », `ProtocolError`…) : le serveur a pu recevoir et
      traiter la requête — l'issue est inconnue.

    Sans preuve d'échec à la connexion, on choisit la prudence : incertain.
    """
    before_send_types = (
        # ConnectTimeoutError couvre NewConnectionError et NameResolutionError,
        # qui en héritent — listés quand même pour la lisibilité.
        urllib3.exceptions.ConnectTimeoutError,
        urllib3.exceptions.NewConnectionError,
        socket.gaierror,
        ConnectionRefusedError,
        requests.ConnectTimeout,
    )
    return any(isinstance(err, before_send_types) for err in _iter_error_chain(exc))

# Le jeton CSRF est lié à la session (à ses cookies), pas à un appel : le redemander avant
# chaque log et chaque image doublait le nombre de requêtes vers Geocaching.com sur un lot
# (20 caches + photos = 20+ allers-retours pour rien). Il est donc mémorisé par session.
#
# Trois façons de le perdre, et c'est voulu :
#  - l'expiration ci-dessous, qui borne la fenêtre pendant laquelle on peut être périmé ;
#  - un envoi rejeté en 401/403, qui le jette et rejoue l'appel avec un jeton frais ;
#  - le remplacement de la session par le service d'authentification (login), qui fait
#    disparaître l'entrée toute seule puisque la clé est faible.
CSRF_TOKEN_TTL_SECONDS = 15 * 60

#: Codes HTTP qui trahissent un jeton périmé ou refusé.
CSRF_REJECTION_STATUSES = (401, 403)

# Nom du champ multipart attendu par Geocaching.com pour le fichier image.
#
# Trois noms étaient essayés à la suite (`file`, `image`, `imageFile`) : sur un refus, le
# même fichier — jusqu'à 10 Mo — repartait donc trois fois avant de rendre l'erreur.
# c:geo poste ses images sur l'API live de Groundspeak avec le champ `image` et l'en-tête
# `CSRF-Token` (GCLogAPI.addLogImage : `bodyForm(null, "image", "image/jpeg", ...)`).
# C'est ce nom qui est figé ici, et un échec est rendu tel quel, sans nouvel envoi.
LOG_IMAGE_FORM_FIELD = 'image'

LOG_DRAFT_IMAGES_URL = f'{WEBSITE_URL}/api/live/v1/logdrafts/images'

_csrf_tokens: 'WeakKeyDictionary[Any, tuple[str, float]]' = WeakKeyDictionary()
_csrf_tokens_lock = threading.Lock()


def is_firm_gc_refusal(result) -> bool:
    """
    La réponse de Geocaching.com prouve-t-elle que le log n'a PAS été créé ?

    Ferme dans deux cas seulement :

    - le site a répondu par une enveloppe d'erreur structurée (`error_message`/
      `error_code` tRPC) : c'est un refus explicite, rien n'a été enregistré ;
    - un 4xx sans enveloppe : la requête a été rejetée avant traitement (WAF,
      endpoint déplacé, corps invalide) — pas après la création du log.

    Tout le reste est incertain : un 200 dont la forme n'est pas reconnue (le
    site a déjà changé la forme de sa réponse une fois, cf. juin 2026 — les logs
    étaient créés mais passaient pour refusés) ou un 5xx peut suivre la création.
    Les classer en échec ferme inviterait à renvoyer un doublon.

    Partagé par les logs de cache (blueprints/logs.py) et de trackables
    (blueprints/trackables.py) : la forme du résultat est celle produite par ce
    module, son interprétation doit donc être la même partout.
    """
    if not isinstance(result, dict):
        return False
    if result.get('error_message') or result.get('error_code'):
        return True
    status = result.get('status')
    return isinstance(status, int) and not isinstance(status, bool) and 400 <= status < 500


class GeocachingSubmitLogsClient:
    def __init__(self, session: Optional[requests.Session] = None) -> None:
        # Utiliser la session du service d'authentification centralisé
        if session is not None:
            self.session = session
        else:
            auth_service = get_auth_service()
            self.session = auth_service.get_session()
        
        self.session.headers.setdefault('User-Agent', GEOAPP_USER_AGENT)

    def get_csrf_token(self, *, force_refresh: bool = False) -> str | None:
        """
        Jeton CSRF de la session, mémorisé d'un appel à l'autre (cf. `_csrf_tokens`).

        `force_refresh` court-circuite le cache : à n'utiliser qu'après un rejet, sinon on
        retombe sur une requête supplémentaire par envoi.
        """
        if not force_refresh:
            cached = self._read_cached_csrf_token()
            if cached is not None:
                return cached

        token = self._fetch_csrf_token()
        if token:
            with _csrf_tokens_lock:
                _csrf_tokens[self.session] = (token, monotonic() + CSRF_TOKEN_TTL_SECONDS)
        else:
            self.invalidate_csrf_token()
        return token

    def _read_cached_csrf_token(self) -> str | None:
        with _csrf_tokens_lock:
            entry = _csrf_tokens.get(self.session)
        if entry is None:
            return None
        token, expires_at = entry
        if monotonic() >= expires_at:
            self.invalidate_csrf_token()
            return None
        return token

    def invalidate_csrf_token(self) -> None:
        """Oublie le jeton mémorisé : le prochain appel en redemandera un."""
        with _csrf_tokens_lock:
            _csrf_tokens.pop(self.session, None)

    @staticmethod
    def _is_csrf_rejection(result: Any) -> bool:
        """L'envoi a-t-il échoué d'une façon qui s'explique par un jeton périmé ?"""
        return (
            isinstance(result, dict)
            and not result.get('ok')
            and result.get('status') in CSRF_REJECTION_STATUSES
            # Une enveloppe d'erreur tRPC prouve que la requête a atteint la
            # procédure métier — la validation CSRF est donc passée, et renouveler
            # le jeton ne changerait strictement rien : c'est un refus métier
            # (« déjà loguée »…). Sans elle, un tel 403 coûterait un second POST
            # inutile dès que le site sert un jeton différent au renouvellement.
            and not result.get('error_message')
            and not result.get('error_code')
        )

    def _fetch_csrf_token(self) -> str | None:
        url = 'https://www.geocaching.com/api/auth/csrf'
        headers = {
            'Accept': 'application/json',
        }

        try:
            resp = self.session.get(url, headers=headers, timeout=30)
            if resp.status_code != 200:
                logger.error('CSRF token request failed: status=%s', resp.status_code)
                return None
            data = resp.json() if resp.content else None
            token = data.get('csrfToken') if isinstance(data, dict) else None
            return token if isinstance(token, str) and token.strip() else None
        except requests.RequestException as e:
            logger.error('Failed to get CSRF token: %s', e)
            return None

    def upload_log_draft_image(
        self,
        *,
        filename: str,
        content: bytes,
        content_type: str,
    ) -> dict[str, Any] | None:
        csrf_token = self.get_csrf_token()
        if not csrf_token:
            logger.error('Could not get CSRF token')
            return None

        result = self._upload_log_draft_image_with_token(filename, content, content_type, csrf_token)

        # Le jeton mémorisé a pu expirer au milieu d'un lot : on le renouvelle et on rejoue
        # une fois, plutôt que de rendre un échec que l'utilisateur devrait relancer.
        if self._is_csrf_rejection(result):
            self.invalidate_csrf_token()
            fresh_token = self.get_csrf_token(force_refresh=True)
            if fresh_token and fresh_token != csrf_token:
                logger.warning('Log image upload rejected (status=%s), retrying with a fresh CSRF token',
                               result.get('status'))
                result = self._upload_log_draft_image_with_token(filename, content, content_type, fresh_token)

        return result

    def _upload_log_draft_image_with_token(
        self,
        filename: str,
        content: bytes,
        content_type: str,
        csrf_token: str,
    ) -> dict[str, Any] | None:
        headers = {
            'Accept': 'application/json',
            'CSRF-Token': csrf_token,
        }
        files = {LOG_IMAGE_FORM_FIELD: (filename, content, content_type)}

        try:
            resp = self.session.post(LOG_DRAFT_IMAGES_URL, headers=headers, files=files, timeout=60)
        except requests.RequestException as e:
            logger.error('Failed to upload log image %r: %s', filename, e)
            return {'ok': False, 'status': 0, 'error': str(e)}

        body_preview = (resp.text or '')[:2000]

        if resp.status_code not in (200, 201):
            logger.error('Log image upload failed for %r: status=%s body=%r',
                         filename, resp.status_code, body_preview)
            return {'ok': False, 'status': resp.status_code, 'body': body_preview}

        try:
            data = resp.json() if resp.content else None
        except ValueError as e:
            logger.error('Log image upload invalid JSON for %r: %s body=%r', filename, e, body_preview)
            return {'ok': False, 'status': resp.status_code, 'body': body_preview}

        if isinstance(data, dict):
            data.setdefault('ok', True)
            return data
        return {'ok': True, 'data': data}

    @staticmethod
    def extract_image_guid(payload: Any) -> str | None:
        if isinstance(payload, dict):
            for key in ('imageGuid', 'ImageGuid', 'guid', 'Guid', 'image_guid', 'imageGUID'):
                value = payload.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
            for value in payload.values():
                guid = GeocachingSubmitLogsClient.extract_image_guid(value)
                if guid:
                    return guid
        if isinstance(payload, list):
            for value in payload:
                guid = GeocachingSubmitLogsClient.extract_image_guid(value)
                if guid:
                    return guid
        return None

    @staticmethod
    def unwrap_trpc_payload(payload: Any) -> dict[str, Any] | None:
        """Extrait le contenu utile d'une réponse tRPC "batch".

        Forme attendue : ``[{"result": {"data": {...}}}]`` (parfois enveloppé
        dans un niveau ``json`` supplémentaire selon le transformer utilisé).
        Retourne None si la réponse n'a pas cette forme (ex: enveloppe d'erreur).
        """
        node = payload
        if isinstance(node, list):
            node = node[0] if node else None
        if not isinstance(node, dict):
            return None

        result = node.get('result')
        if not isinstance(result, dict):
            return None

        data = result.get('data')
        if isinstance(data, dict) and 'logReferenceCode' not in data and isinstance(data.get('json'), dict):
            data = data['json']
        return data if isinstance(data, dict) else None

    @staticmethod
    def extract_trpc_error_info(payload: Any) -> dict[str, Any] | None:
        """Détails d'une enveloppe d'erreur tRPC, ou None si la réponse n'en est pas une.

        Forme attendue : ``[{"error": {"message": ..., "data": {"code": "CONFLICT",
        "httpStatus": 409}}}]`` (parfois enveloppé dans un niveau ``json``
        supplémentaire selon le transformer, comme pour les réponses utiles).

        Le message est rendu tel quel, mais c'est `code`/`http_status` qui doivent
        servir à décider quoi faire de l'erreur : eux sont stables, alors que le
        message est un texte d'interface que Geocaching.com peut reformuler ou
        localiser du jour au lendemain.

        Returns:
            ``{'message': str|None, 'code': str|None, 'http_status': int|None}``,
            ou None si l'enveloppe ne porte pas de nœud d'erreur.
        """
        node = payload
        if isinstance(node, list):
            node = node[0] if node else None
        if not isinstance(node, dict):
            return None

        error = node.get('error')
        if not isinstance(error, dict):
            return None

        candidates = [error]
        inner = error.get('json')
        if isinstance(inner, dict):
            candidates.insert(0, inner)

        message = None
        code = None
        http_status = None
        for candidate in candidates:
            if message is None:
                value = candidate.get('message')
                if isinstance(value, str) and value.strip():
                    message = value.strip()

            # `error.code` est le code numérique JSON-RPC (-32603...) : le code
            # exploitable est celui de `error.data.code` ("CONFLICT", "NOT_FOUND"...).
            data = candidate.get('data')
            if isinstance(data, dict):
                if code is None:
                    value = data.get('code')
                    if isinstance(value, str) and value.strip():
                        code = value.strip()
                if http_status is None:
                    value = data.get('httpStatus')
                    if isinstance(value, int) and not isinstance(value, bool):
                        http_status = value

        return {'message': message, 'code': code, 'http_status': http_status}

    @staticmethod
    def extract_trpc_error(payload: Any) -> str | None:
        """Récupère le message d'erreur d'une enveloppe tRPC, si présent."""
        info = GeocachingSubmitLogsClient.extract_trpc_error_info(payload)
        return info.get('message') if info else None

    def submit_geocache_log(
        self,
        gc_code: str,
        *,
        log_type_id: int,
        log_text: str,
        visited_date: date_type,
        images: list[str] | None = None,
        used_favorite_point: bool | None = None,
        trackables: list[tuple[str, int]] | None = None,
    ) -> dict[str, Any] | None:
        """
        Envoie un log de cache.

        `trackables` : actions sur les TBs de mon inventaire, en couples
        (code public TBxxx, id du type de log trackable : 75 visité, 14 déposé).
        « Ne rien faire » ne s'envoie pas : le TB est simplement absent de la liste.

        Lève ``LogSubmitNetworkError`` si la réponse distante n'a pas été reçue :
        un timeout en lecture peut arriver après la création du log (et de ses
        dépôts de TBs) côté site — l'appelant doit distinguer ce cas d'un échec
        certain au lieu de renvoyer à l'aveugle.
        """
        gc_code = gc_code.strip().upper()
        if not gc_code:
            return None

        csrf_token = self.get_csrf_token()
        if not csrf_token:
            logger.error('Could not get CSRF token')
            return None

        safe_images: list[str] = []
        if isinstance(images, list):
            for value in images:
                if isinstance(value, str) and value.strip():
                    safe_images.append(value.strip())

        # Corps du log, identique à celui construit par c:geo (buildLogBodyNode).
        # logDate : timestamp local sans fuseau, ex "2026-07-26T12:00:00".
        log_body: dict[str, Any] = {
            'images': safe_images,
            'logDate': datetime.combine(visited_date, time(12, 0, 0)).isoformat(timespec='seconds'),
            'logText': log_text,
            'logType': log_type_id,
            'trackables': self.build_trackables_payload(trackables),
            'geocacheReferenceCode': '',
        }
        if used_favorite_point is not None:
            log_body['usedFavoritePoint'] = bool(used_favorite_point)

        result = self._submit_log_with_token(gc_code, log_body, csrf_token)

        # Le jeton mémorisé a pu expirer au milieu d'un lot : on le renouvelle et on rejoue
        # une fois, plutôt que de rendre un échec que l'utilisateur devrait relancer.
        if self._is_csrf_rejection(result):
            self.invalidate_csrf_token()
            fresh_token = self.get_csrf_token(force_refresh=True)
            if fresh_token and fresh_token != csrf_token:
                logger.warning('Log submit rejected for %s (status=%s), retrying with a fresh CSRF token',
                               gc_code, result.get('status'))
                result = self._submit_log_with_token(gc_code, log_body, fresh_token)

        return result

    @staticmethod
    def build_trackables_payload(trackables: list[tuple[str, int]] | None) -> list[dict[str, Any]]:
        """Champ `trackables` du log de cache, au format de c:geo (GCWebLogTrackable)."""
        payload: list[dict[str, Any]] = []
        seen: set[str] = set()
        for code, log_type_id in trackables or []:
            code = (code or '').strip().upper()
            # 1 = « Ne rien faire » chez c:geo : on ne l'envoie pas.
            if not code or code in seen or not isinstance(log_type_id, int) or log_type_id <= 1:
                continue
            seen.add(code)
            payload.append({'trackableCode': code, 'trackableLogTypeId': log_type_id})
        return payload

    def submit_trackable_log(
        self,
        tb_code: str,
        *,
        tracking_code: str | None,
        log_type_id: int,
        log_text: str,
        visited_date: date_type,
        geocache_code: str | None = None,
        images: list[str] | None = None,
    ) -> dict[str, Any] | None:
        """
        Envoie un log de trackable seul (`web.logs.createTrackableLog`).

        Corps identique à c:geo : `trackingCode` prouve qu'on a le TB sous les yeux
        (il peut être nul pour une simple note sur un TB qu'on détient) ;
        `geocacheReferenceCode` n'est envoyé que pour « Retiré de la cache ».
        Le code de suivi n'est jamais écrit dans les logs applicatifs.

        Lève ``LogSubmitNetworkError`` si la réponse distante n'a pas été reçue
        (l'appelant décide alors quoi faire — jamais de nouvel envoi automatique).
        """
        tb_code = (tb_code or '').strip().upper()
        if not tb_code:
            return None

        csrf_token = self.get_csrf_token()
        if not csrf_token:
            logger.error('Could not get CSRF token')
            return None

        body: dict[str, Any] = {
            'images': [v.strip() for v in images or [] if isinstance(v, str) and v.strip()],
            'logDate': datetime.combine(visited_date, time(12, 0, 0)).isoformat(timespec='seconds'),
            'logText': log_text,
            'logType': log_type_id,
            'trackingCode': (tracking_code or '').strip().upper() or None,
        }
        if log_type_id in TRACKABLE_LOG_TYPES_NEEDING_GEOCACHE and geocache_code:
            body['geocacheReferenceCode'] = geocache_code.strip().upper()

        result = self._post_trackable_log(tb_code, body, csrf_token)
        if self._is_csrf_rejection(result):
            self.invalidate_csrf_token()
            fresh_token = self.get_csrf_token(force_refresh=True)
            if fresh_token and fresh_token != csrf_token:
                logger.warning('Trackable log rejected for %s (status=%s), retrying with a fresh CSRF token',
                               tb_code, result.get('status'))
                result = self._post_trackable_log(tb_code, body, fresh_token)
        return result

    def _post_trackable_log(self, tb_code: str, body: dict[str, Any], csrf_token: str) -> dict[str, Any] | None:
        headers = {
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'CSRF-Token': csrf_token,
        }
        response = self._post_json(
            TRPC_CREATE_TRACKABLE_LOG_URL,
            params={'batch': '1'},
            payload={'0': {'referenceCode': tb_code, 'body': body}},
            headers=headers,
            gc_code=tb_code,
            secrets=(body.get('trackingCode') or '',),
        )
        status, data, body_preview = response
        secret = body.get('trackingCode')
        if secret and data is not None:
            # Même masque que l'extrait : le message d'erreur part lui aussi dans les logs.
            data = json.loads(json.dumps(data).replace(secret, '***'))
        result = self._interpret_trpc_log_response(tb_code, status, data, body_preview)
        # La réponse reprend le corps envoyé, code de suivi compris.
        result.pop('trackingCode', None)
        return result

    def _submit_log_with_token(
        self,
        gc_code: str,
        log_body: dict[str, Any],
        csrf_token: str,
    ) -> dict[str, Any] | None:
        headers = {
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'CSRF-Token': csrf_token,
        }

        result = self._post_log_trpc(gc_code, log_body, headers)

        # Le repli vers l'ancien endpoint REST ne se justifie que si l'endpoint tRPC
        # lui-même est absent (site revenu en arrière / déploiement partiel) — donc
        # un 404/405 SANS enveloppe d'erreur tRPC. Un 404/405 portant une erreur
        # structurée est un refus métier (cache introuvable, verrouillée…) : le site
        # a bien compris la requête, et y répondre par un second POST vers un
        # endpoint retiré serait au mieux inutile, au pire un envoi en double.
        endpoint_missing = (
            isinstance(result, dict)
            and not result.get('ok')
            and result.get('status') in (404, 405)
            and not result.get('error_message')
            and not result.get('error_code')
        )
        if endpoint_missing:
            logger.warning('tRPC log endpoint unavailable for %s (status=%s), falling back to legacy endpoint',
                           gc_code, result.get('status'))
            legacy = self._post_log_legacy(gc_code, log_body, headers)
            if legacy is not None and (not isinstance(legacy, dict) or legacy.get('logReferenceCode')):
                return legacy

        return result

    def _post_log_trpc(
        self,
        gc_code: str,
        log_body: dict[str, Any],
        headers: dict[str, str],
    ) -> dict[str, Any] | None:
        payload = {'0': {'referenceCode': gc_code, 'body': log_body}}

        # LogSubmitNetworkError remonte : un timeout en lecture peut suivre la
        # création du log côté site, l'appelant le classe (jamais de re-POST ici).
        response = self._post_json(
            TRPC_CREATE_GEOCACHE_LOG_URL,
            params={'batch': '1'},
            payload=payload,
            headers=headers,
            gc_code=gc_code,
        )

        return self._interpret_trpc_log_response(gc_code, *response)

    def _interpret_trpc_log_response(
        self,
        gc_code: str,
        status: int,
        data: Any,
        body_preview: str,
    ) -> dict[str, Any]:
        """Réponse tRPC d'un envoi de log (cache ou trackable) → dict `ok`/`logReferenceCode`/erreur."""
        error_info = self.extract_trpc_error_info(data)
        if error_info:
            logger.error('Log submit rejected for %s: status=%s code=%r http_status=%r message=%r',
                         gc_code, status, error_info.get('code'), error_info.get('http_status'),
                         error_info.get('message'))
            rejection: dict[str, Any] = {
                'ok': False,
                'status': status,
                'body': body_preview,
            }
            # Le lot tRPC répond parfois 200 avec l'erreur dans l'enveloppe :
            # `error_http_status` est alors le seul statut qui décrit l'échec.
            if error_info.get('message'):
                rejection['error_message'] = error_info['message']
            if error_info.get('code'):
                rejection['error_code'] = error_info['code']
            if error_info.get('http_status'):
                rejection['error_http_status'] = error_info['http_status']
            return rejection

        unwrapped = self.unwrap_trpc_payload(data)
        if unwrapped is None or not unwrapped.get('logReferenceCode'):
            logger.error('Log submit returned no logReferenceCode for %s: status=%s body=%r',
                         gc_code, status, body_preview)
            return {
                'ok': status == 200,
                'status': status,
                'body': body_preview,
            }

        unwrapped.setdefault('ok', True)
        return unwrapped

    def _post_log_legacy(
        self,
        gc_code: str,
        log_body: dict[str, Any],
        headers: dict[str, str],
    ) -> dict[str, Any] | None:
        payload = {key: value for key, value in log_body.items() if key != 'geocacheReferenceCode'}

        response = self._post_json(
            LEGACY_CREATE_GEOCACHE_LOG_URL.format(gc_code=gc_code),
            params=None,
            payload=payload,
            headers=headers,
            gc_code=gc_code,
        )

        status, data, body_preview = response
        if not isinstance(data, dict):
            return {'ok': False, 'status': status, 'body': body_preview}

        data.setdefault('ok', status == 200)
        return data

    def _post_json(
        self,
        url: str,
        *,
        params: dict[str, str] | None,
        payload: dict[str, Any],
        headers: dict[str, str],
        gc_code: str,
        secrets: tuple[str, ...] = (),
    ) -> tuple[int, Any, str] | None:
        """
        POST JSON et retourne (status, json_décodé_ou_None, extrait_du_corps).

        `secrets` (le code de suivi d'un TB) est masqué dans l'extrait, qui part
        dans les logs applicatifs et dans la réponse renvoyée au frontend.

        Lève ``LogSubmitNetworkError`` sur erreur réseau : un timeout en lecture
        peut arriver *après* la création du log côté site — l'appelant doit
        traiter ce cas distinctement au lieu de réessayer à l'aveugle.
        """
        try:
            resp = self.session.post(url, params=params, json=payload, headers=headers, timeout=60)
        except requests.ConnectionError as e:
            if connection_failed_before_send(e):
                # Connexion impossible (DNS, refusé, timeout de connexion) : la
                # requête n'a pas pu partir, réessayer est sans risque.
                logger.error('Failed to submit log for %s: %s', gc_code, type(e).__name__)
                raise LogSubmitNetworkError(
                    f'Connexion impossible pour {gc_code} ({type(e).__name__})',
                    outcome='network_failed_before_response',
                ) from e
            # Connexion établie puis cassée (reset, « Remote end closed connection »…) :
            # ConnectionError ne veut PAS dire « rien n'est parti » — le serveur a pu
            # recevoir et traiter la requête entière avant que ça coupe.
            logger.error('Failed to submit log for %s: %s', gc_code, type(e).__name__)
            raise LogSubmitNetworkError(
                f'Connexion coupée après établissement pour {gc_code} ({type(e).__name__})',
                outcome='unknown_remote_outcome',
            ) from e
        except requests.RequestException as e:
            # ReadTimeout & co : la requête a pu être traitée côté serveur.
            logger.error('Failed to submit log for %s: %s', gc_code, type(e).__name__)
            raise LogSubmitNetworkError(
                f'Réponse interrompue pour {gc_code} ({type(e).__name__})',
                outcome='unknown_remote_outcome',
            ) from e

        body_preview = (resp.text or '')[:2000]
        for secret in secrets:
            if secret:
                body_preview = body_preview.replace(secret, '***')
        if resp.status_code != 200:
            logger.error('Log submit failed for %s: status=%s body=%r', gc_code, resp.status_code, body_preview)

        try:
            data = resp.json() if resp.content else None
        except ValueError as e:
            logger.error('Log submit invalid JSON for %s: %s body=%r', gc_code, e, body_preview)
            data = None

        return resp.status_code, data, body_preview
