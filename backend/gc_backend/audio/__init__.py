"""Analyse des fichiers audio d'une géocache.

Lot 1 (2026-12-21) : structure du fichier, métadonnées, données cachées dans le
fichier lui-même. Le moteur est écrit en Python pur, sans décodeur audio : il
lit les octets, pas le son.
"""

from .analysis import AudioAnalysis, analyze_audio_bytes
from .structure import parse_structure

__all__ = ['AudioAnalysis', 'analyze_audio_bytes', 'parse_structure']
