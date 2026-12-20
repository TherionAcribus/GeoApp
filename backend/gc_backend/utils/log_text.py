"""Empreinte de texte de log, pour la réconciliation après envoi incertain.

Partagée par les logs de trackables (blueprints/trackables.py) et de géocaches
(blueprints/logs.py) : retrouver *le même* log exige exactement la même
comparaison des deux côtés.
"""
from __future__ import annotations

import html as html_lib
import re


def log_text_fingerprint(text, *, is_html: bool = False) -> str:
    """
    Empreinte de texte pour comparer le corps envoyé (markdown brut) au texte
    rendu par le site : les balises sont retirées côté HTML, les liens et images
    Markdown réduits à ce que le HTML en garde, puis tout caractère non
    alphanumérique est ignoré — « **super** » et « <strong>super</strong> »
    se rejoignent. Le but est de retrouver *le même* log : un écart restant
    rend la réconciliation ambiguë, jamais « absent » à tort.

    Un texte déjà débarrassé de son HTML (le logbook des caches passe par
    `_clean_log_text`) se fingerprinte avec `is_html=False` : les réductions
    markdown y sont sans effet, il ne reste que la normalisation — ce qui est
    précisément ce qu'il faut pour le comparer au corps envoyé.
    """
    if is_html:
        text = re.sub(r'<[^>]+>', '', text or '')
    else:
        text = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', text or '')          # image : rien en texte
        text = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', text)             # lien : son libellé
    text = html_lib.unescape(text or '')
    return re.sub(r'[^\w]+', '', text.lower())
