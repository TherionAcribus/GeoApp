"""Moteur de stéganographie des images (spec : documentation/steganographie-spec.md).

Le moteur ne dépend ni de Flask ni de la base : il reçoit des octets et rend
des objets sérialisables. Seul ``loader`` touche à la base et au réseau, avec
des imports paresseux, pour que le plugin ``steg_image_analyzer`` et les routes
de l'atelier partagent la même façon de choisir les octets à analyser.
"""

from .analysis import ImageAnalysis, analyze_image_bytes
from .image_context import ImageContext
from .results import Finding
from .source import best_original_url, hosting_warnings

__all__ = [
    'Finding',
    'ImageAnalysis',
    'ImageContext',
    'analyze_image_bytes',
    'best_original_url',
    'hosting_warnings',
]
