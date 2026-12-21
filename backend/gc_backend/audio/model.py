"""Structure lue dans un fichier audio : format, balises, objets joints, zones de données.

Les positions (``offset``, ``length``) sont celles du fichier d'origine. Une
balise ID3v2 « désynchronisée » en entier n'a plus de correspondance octet à
octet : ses éléments portent alors la position de la balise elle-même.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from gc_backend.steganography.file_structure import Segment


@dataclass
class AudioTag:
    """Un texte des métadonnées (titre, commentaire, paroles…)."""

    source: str
    """Balise ou bloc d'origine : ``ID3v2.3``, ``ID3v1``, ``APEv2``, ``RIFF INFO``, ``Vorbis``…"""
    key: str
    """Identifiant brut : trame ID3 ``COMM``, champ ``ICMT``, clé Vorbis ``COMMENT``…"""
    label: str
    """Nom lisible en français (« Commentaire », « Titre »…)."""
    text: str
    offset: int
    length: int
    technical: bool = False
    """Valeur posée par un logiciel (date, encodeur, numéro de piste) : listée, pas signalée."""
    free_text: bool = False
    """Champ fait pour un texte libre (commentaire, paroles, description) : classé plus haut."""

    def to_dict(self) -> Dict[str, Any]:
        return {
            'source': self.source,
            'key': self.key,
            'label': self.label,
            'text': self.text,
            'offset': self.offset,
            'length': self.length,
            'technical': self.technical,
        }


@dataclass
class AudioObject:
    """Un contenu binaire joint au fichier : pochette, fichier encapsulé, données privées."""

    kind: str
    """``picture`` (pochette), ``file`` (GEOB, fichier joint), ``private`` (PRIV, données
    d'application), ``binary`` (trame ou champ inconnu)."""
    source: str
    key: str
    data: bytes
    offset: int
    length: int
    description: str = ''
    mime: str = ''
    filename: str = ''
    benign: bool = False
    """Contenu connu laissé par un logiciel (PRIV de Windows Media…) : pas un indice."""

    def to_dict(self) -> Dict[str, Any]:
        return {
            'kind': self.kind,
            'source': self.source,
            'key': self.key,
            'description': self.description,
            'mime': self.mime,
            'filename': self.filename,
            'size': len(self.data),
            'offset': self.offset,
            'length': self.length,
        }


@dataclass
class HeaderBits:
    """Un bit d'en-tête relevé trame par trame (bit privé MP3…)."""

    name: str
    label: str
    bits: List[int]


@dataclass
class AudioStructure:
    format: Optional[str]
    """``WAV``, ``AIFF``, ``MP3``, ``AAC``, ``FLAC``, ``OGG``, ``MP4`` ou ``None`` (inconnu)."""
    size: int
    logical_end: int
    """Fin du flux audio telle que la voit un lecteur."""
    tail_start: int
    """Début des balises de fin (ID3v1, APE, Lyrics3) ; égal à ``size`` s'il n'y en a pas."""
    codec: Optional[str] = None
    sample_rate: Optional[int] = None
    channels: Optional[int] = None
    bits_per_sample: Optional[int] = None
    duration: Optional[float] = None
    bitrate: Optional[int] = None
    """Débit moyen en kbit/s."""
    encoder: Optional[str] = None
    segments: List[Segment] = field(default_factory=list)
    audio_ranges: List[Tuple[int, int]] = field(default_factory=list)
    """Zones (début, fin) des échantillons ou trames audio."""
    metadata_ranges: List[Tuple[int, int]] = field(default_factory=list)
    """Zones des balises et blocs de texte (pour ne pas y « trouver » un XML attendu)."""
    tags: List[AudioTag] = field(default_factory=list)
    objects: List[AudioObject] = field(default_factory=list)
    unknown_blocks: List[Segment] = field(default_factory=list)
    """Blocs ou trames qu'aucun logiciel connu n'écrit (``info['container']`` : où)."""
    filled_padding: List[Segment] = field(default_factory=list)
    """Remplissage (JUNK, PADDING, fin de balise ID3) qui contient autre chose que des zéros."""
    gaps: List[Tuple[int, int]] = field(default_factory=list)
    """Octets glissés entre deux trames (MP3, AAC, Ogg)."""
    leading: Optional[Tuple[int, int]] = None
    """Octets entre la balise de tête et la première trame (MP3, AAC)."""
    header_bits: List[HeaderBits] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    @property
    def trailing_range(self) -> Optional[Tuple[int, int]]:
        if self.tail_start > self.logical_end:
            return self.logical_end, self.tail_start
        return None

    @property
    def trailing_length(self) -> int:
        rng = self.trailing_range
        return rng[1] - rng[0] if rng else 0
