"""Contexte d'une image : octets d'origine, structure et représentations natives.

Chargé une seule fois par analyse (spec § 4). Les représentations en pixels
sont calculées à la demande et ne convertissent **jamais** l'image d'office :
une image à palette garde ses indices, une image en niveaux de gris son canal
unique. Les lots suivants (atelier, LSB) ajouteront les vues par canal.
"""

from __future__ import annotations

import io
from typing import Optional

from .file_structure import FileStructure, parse_structure

MAX_PIXELS = 50_000_000


class ImageContext:
    def __init__(self, raw: bytes) -> None:
        self.raw = raw
        self.structure: FileStructure = parse_structure(raw)
        self.format: Optional[str] = self.structure.format
        self.width: Optional[int] = None
        self.height: Optional[int] = None
        self.mode: Optional[str] = None
        self.frame_count: int = 1
        self.bit_depth: Optional[int] = None
        """Bits par composante tels que stockés dans le fichier (8 le plus souvent, 16 pour certains PNG)."""
        self.open_error: Optional[str] = None
        self._read_header()

    def _read_header(self) -> None:
        if self.structure.format == 'PNG':
            for seg in self.structure.segments:
                if seg.name == 'IHDR' and 'bit_depth' in seg.info:
                    self.bit_depth = int(seg.info['bit_depth'])
                    break
        try:
            from PIL import Image

            with Image.open(io.BytesIO(self.raw)) as img:
                self.format = img.format or self.format
                self.width, self.height = img.size
                self.mode = img.mode
                self.frame_count = int(getattr(img, 'n_frames', 1) or 1)
        except Exception as exc:  # noqa: BLE001 - fichier corrompu, format inconnu…
            self.open_error = str(exc) or exc.__class__.__name__
            return
        if self.bit_depth is None:
            self.bit_depth = 16 if self.mode in ('I;16', 'I;16B', 'I;16L') else 8

    @property
    def pixel_count(self) -> int:
        return (self.width or 0) * (self.height or 0)

    @property
    def is_truncated_16bit_color(self) -> bool:
        """PNG couleur à 16 bits par canal que Pillow ramène à 8 bits (spec § 2.3)."""
        return self.format == 'PNG' and self.bit_depth == 16 and self.mode in ('RGB', 'RGBA')

    def native(self, frame: int = 0):
        """Image Pillow dans son mode natif (copie détachée du fichier).

        Les frames d'un GIF animé sont décodées **isolément** (``gif_frame_bytes``) :
        Pillow convertit en RGB toute frame après la première qui a sa propre
        palette, ce qui perdrait ses indices.
        """
        from PIL import Image

        if self.pixel_count > MAX_PIXELS:
            raise ValueError(f'Image trop grande ({self.pixel_count} pixels, limite {MAX_PIXELS}).')
        if self.structure.format == 'GIF' and self.frame_count > 1:
            single = self.gif_frame_bytes(frame)
            if single is not None:
                with Image.open(io.BytesIO(single)) as img:
                    img.load()
                    return img.copy()
        with Image.open(io.BytesIO(self.raw)) as img:
            if frame:
                img.seek(frame)
            return img.copy()

    def gif_frame_bytes(self, frame: int) -> Optional[bytes]:
        """GIF autonome ne contenant que la frame ``frame`` (sans les précédentes superposées)."""
        segments = self.structure.segments
        images = [i for i, seg in enumerate(segments) if seg.name == 'image']
        if not 0 <= frame < len(images):
            return None
        index = images[frame]
        parts = [seg for seg in segments if seg.name in ('header', 'global_palette')]
        previous = segments[index - 1] if index > 0 else None
        if previous is not None and previous.name == 'graphic_control':
            parts.append(previous)
        parts.append(segments[index])
        return b''.join(self.raw[seg.offset:seg.end] for seg in parts) + b'\x3b'
