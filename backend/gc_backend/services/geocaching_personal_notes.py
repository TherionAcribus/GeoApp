from __future__ import annotations

import json
import logging
import re
from html import unescape
from typing import Optional

import requests

from .geocaching_auth import get_auth_service
from .geocaching_logs import GeocachingLogsClient

logger = logging.getLogger(__name__)


# Limite de la note personnelle Geocaching.com, documentée par les clients
# tiers (Cachly, c:geo) : au-delà, GC.com tronque ou rejette.
GC_PERSONAL_NOTE_MAX_CHARS = 2500


class PersonalNoteFetchError(RuntimeError):
    """La page GC.com n'a pas pu être récupérée (réseau, HTTP, cache introuvable).

    Distinct du cas « aucune note sur la page » (retour `None`) : une erreur de
    lecture ne doit jamais être interprétée comme une note absente, sinon le
    cache local serait effacé à tort.
    """


class GeocachingPersonalNotesClient:
    def __init__(self, session: Optional[requests.Session] = None) -> None:
        # Utiliser la session du service d'authentification centralisé
        if session is not None:
            self.session = session
        else:
            auth_service = get_auth_service()
            self.session = auth_service.get_session()
        # Le User-Agent provient de la session partagée (GEOAPP_USER_AGENT) ;
        # ne pas le surcharger ici pour rester cohérent sur toute la session.

    def _get_user_token(self, gc_code: str) -> str | None:
        client = GeocachingLogsClient(session=self.session)
        return client._get_user_token(gc_code)  # type: ignore[attr-defined]

    def update_personal_note(self, gc_code: str, note: str) -> dict:
        """Envoie la note vers GC.com. Retourne ``{'ok': bool, 'error': str|None}``.

        Un HTTP 200 ne suffit pas à déclarer le succès : une session expirée
        fait rediriger vers la page de connexion, ce qui — redirections
        suivies — se présente comme un 200 HTML trompeur alors que la note
        n'a jamais été enregistrée. D'où : redirections non suivies et 3xx
        rejetés, et toute réponse HTML considérée comme un échec (un page
        method ASP.NET répond du JSON en cas de succès). Même convention de
        retour que `GeocachingPushCoordinatesClient`.
        """
        gc_code = gc_code.strip().upper()
        if not gc_code:
            return {'ok': False, 'error': 'Code GC manquant'}

        token = self._get_user_token(gc_code)
        if not token:
            logger.error("Could not get userToken for %s", gc_code)
            return {'ok': False, 'error': f"Impossible d'obtenir le userToken pour {gc_code} — vérifiez la connexion à Geocaching.com"}

        url = "https://www.geocaching.com/seek/cache_details.aspx/SetUserCacheNote"
        payload = {
            "dto": {
                "et": note,
                "ut": token,
            }
        }

        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "X-Requested-With": "XMLHttpRequest",
        }

        try:
            logger.info("Updating personal note on Geocaching.com for %s", gc_code)
            resp = self.session.post(url, json=payload, headers=headers, timeout=30, allow_redirects=False)
            logger.debug("SetUserCacheNote status=%s", resp.status_code)

            if 300 <= resp.status_code < 400:
                location = resp.headers.get('Location', '')
                logger.error("SetUserCacheNote redirected for %s -> %s", gc_code, location)
                return {'ok': False, 'error': 'Requête rejetée par Geocaching.com (redirection — la connexion à Geocaching.com a probablement expiré)'}

            if resp.status_code != 200:
                logger.error("SetUserCacheNote failed for %s: status=%s", gc_code, resp.status_code)
                return {'ok': False, 'error': f'Geocaching.com a répondu HTTP {resp.status_code}'}

            content_type = (resp.headers.get('Content-Type') or '').lower()
            body = (resp.text or '').lstrip()
            if 'html' in content_type or body.startswith('<'):
                logger.error("SetUserCacheNote returned HTML for %s: %r", gc_code, body[:200])
                return {'ok': False, 'error': "Geocaching.com a répondu une page HTML au lieu d'un accusé JSON — la connexion a probablement expiré"}

            try:
                data = resp.json()
                logger.debug("SetUserCacheNote response JSON type=%s", type(data))
            except Exception:  # pragma: no cover
                data = None

            return {'ok': True}
        except requests.RequestException as e:
            logger.error("Failed to update personal note for %s: %s", gc_code, e)
            return {'ok': False, 'error': str(e)}

    def get_personal_note(self, gc_code: str) -> str | None:
        gc_code = gc_code.strip().upper()
        if not gc_code:
            return None

        url = f"https://www.geocaching.com/geocache/{gc_code}"
        headers = {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }

        try:
            logger.info("Fetching personal note from Geocaching.com page for %s", gc_code)
            resp = self.session.get(url, headers=headers, timeout=30)
            if resp.status_code == 404:
                # Une page introuvable n'est pas une note vide : on ne peut pas
                # savoir ce que GC.com contient, donc on refuse de trancher.
                logger.warning("Geocache %s not found (404) when fetching personal note", gc_code)
                raise PersonalNoteFetchError(f"Geocache {gc_code} introuvable sur Geocaching.com (404)")
            resp.raise_for_status()

            html = resp.text or ""

            def _clean_note_text(raw: str) -> str:
                text = re.sub(r"<br\s*/?>", "\n", raw, flags=re.IGNORECASE)
                # Les balises de bloc marquent des fins de ligne/paragraphe :
                # </p> sépare des paragraphes (ligne vide), les autres un simple saut.
                text = re.sub(r"</p\s*>", "\n\n", text, flags=re.IGNORECASE)
                text = re.sub(r"</(?:div|li|tr)>", "\n", text, flags=re.IGNORECASE)
                text = re.sub(r"<[^>]+>", "", text)
                # html.unescape couvre toutes les entités (&eacute;, &#233;,
                # &ccedil;, ...) en une seule passe — sans re-décoder ce qui ne
                # doit pas l'être (« &amp;lt; » devient « &lt; », pas « < »).
                text = unescape(text)
                # &nbsp; devient U+00A0 : normalisé en espace simple pour que
                # le collapse ci-dessous le traite comme les autres espaces.
                text = text.replace("\xa0", " ")
                # Normalisation type HTML : on collapse les espaces/tabs inline
                # (sans toucher aux \n qu'on vient de réintroduire depuis <br>/balises bloc).
                text = re.sub(r"[ \t]+", " ", text)
                # Espaces en debut/fin de chaque ligne (sans fusionner les \n entre eux).
                text = re.sub(r"[ \t]+\n", "\n", text)
                text = re.sub(r"\n[ \t]+", "\n", text)
                # Plus de 2 sauts de ligne consecutifs -> un seul saut de paragraphe.
                text = re.sub(r"\n{3,}", "\n\n", text)
                return text.strip()

            # 1) Nouveau design GC.com : texte affiché dans srOnlyCacheNote / viewCacheNote
            display_patterns = [
                r"<div[^>]*id=\"srOnlyCacheNote\"[^>]*>(.*?)</div>",
                r"<button[^>]*id=\"viewCacheNote\"[^>]*>(.*?)</button>",
            ]

            for pattern in display_patterns:
                display_match = re.search(pattern, html, re.IGNORECASE | re.DOTALL)
                if display_match:
                    cleaned = _clean_note_text(display_match.group(1))
                    if cleaned:
                        logger.debug(
                            "Extracted personal note for %s via display pattern %s: %r",
                            gc_code,
                            pattern,
                            cleaned[:120],
                        )
                        return cleaned

            # 2) Ancien design : <textarea> avec id ou name contenant cacheNote
            textarea_patterns = [
                r"<textarea[^>]*(?:id|name)\s*=\s*\"[^\"]*cacheNote[^\"]*\"[^>]*>(.*?)</textarea>",
                r"<textarea[^>]*cacheNote[^>]*>(.*?)</textarea>",
            ]

            for pattern in textarea_patterns:
                textarea_match = re.search(pattern, html, re.IGNORECASE | re.DOTALL)
                if textarea_match:
                    cleaned = _clean_note_text(textarea_match.group(1))
                    if cleaned:
                        logger.debug(
                            "Extracted personal note for %s via textarea pattern %s: %r",
                            gc_code,
                            pattern,
                            cleaned[:120],
                        )
                        return cleaned

            # 3) Tentative sur des patterns JSON éventuels intégrés dans la page
            json_patterns = [
                r'"cacheNote"\s*:\s*"([^\"]*)"',
                r'"UserCacheNote"\s*:\s*"([^\"]*)"',
                r'"PersonalCacheNote"\s*:\s*"([^\"]*)"',
            ]

            for pattern in json_patterns:
                json_match = re.search(pattern, html, re.IGNORECASE)
                if json_match:
                    raw = json_match.group(1)
                    # json.loads décode correctement les échappements JSON
                    # (newline, é, ...) sans toucher aux caractères UTF-8 en
                    # clair — contrairement à unicode_escape qui les interprétait
                    # en latin-1 et transformait « é » en « Ã© ».
                    try:
                        text = json.loads(f'"{raw}"')
                    except ValueError:
                        text = raw
                    cleaned = _clean_note_text(text)
                    logger.debug(
                        "Extracted personal note for %s via JSON pattern %s: %r",
                        gc_code,
                        pattern,
                        cleaned[:120],
                    )
                    return cleaned or None

            # 4) Logging de debug: essayer de trouver 'cacheNote' dans la page pour inspection ultérieure
            lower_html = html.lower()
            idx = lower_html.find("cachenote")
            if idx != -1:
                start = max(0, idx - 200)
                end = min(len(html), idx + 200)
                snippet = html[start:end]
                logger.warning(
                    "Personal note not parsed for %s, but 'cacheNote' found. HTML snippet: %r",
                    gc_code,
                    snippet,
                )
            else:
                logger.warning("Personal note not found and 'cacheNote' substring absent for %s", gc_code)

            return None
        except PersonalNoteFetchError:
            raise
        except requests.RequestException as e:
            logger.error("Failed to fetch personal note for %s: %s", gc_code, e)
            raise PersonalNoteFetchError(f"Impossible de lire la page de {gc_code} sur Geocaching.com") from e
