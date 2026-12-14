"""Types de résultats de l'analyse stéganographique."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Optional

# Seuil à partir duquel un résultat mérite l'attention (badge STEG de la galerie).
NOTABLE_RELEVANCE = 50


@dataclass
class Finding:
    """Un indice trouvé dans une image.

    ``relevance`` (0-100) sert à classer les résultats : ce n'est pas une
    probabilité, l'interface ne doit pas l'afficher en pourcentage.
    """

    kind: str
    """Famille : ``trailing_data``, ``embedded_file``, ``metadata_text``,
    ``unknown_chunk``, ``unexpected_segment``, ``structure_error``…"""

    title: str
    """Intitulé court, en français, lisible tel quel."""

    relevance: int
    detail: str = ''
    """Explication d'une ou deux phrases."""

    preview: str = ''
    """Texte ou hexadécimal tronqué du contenu trouvé."""

    offset: Optional[int] = None
    length: Optional[int] = None
    """Position et taille dans le fichier, quand le résultat y correspond."""

    file_type: Optional[str] = None
    """Type reconnu par signature (``zip``, ``png``…), le cas échéant."""

    coordinates: Optional[Dict[str, Any]] = None
    """Résultat de ``detect_gps_coordinates`` quand des coordonnées sont trouvées."""

    data: Dict[str, Any] = field(default_factory=dict)
    """Détails propres au type de résultat (liste d'un ZIP, mot-clé PNG…)."""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
