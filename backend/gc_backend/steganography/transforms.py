"""Vues de l'atelier stégano : canaux, plans de bits, transparence (spec § 5.2, lot 2).

Chaque frame est découpée en **canaux** (R, G, B, A, L pour le gris, I pour
les indices de palette), conservés dans leur profondeur réelle : un canal
16 bits garde son octet faible. Les vues sont calculées ici, côté backend,
parce que le ``<canvas>`` du navigateur perd le RVB des pixels transparents
(spec § 2.4).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageOps

from .image_context import ImageContext
from .png16 import Png16Error, decode_png16, is_png16
from .source import hosting_warnings

CHANNEL_ORDER = ['R', 'G', 'B', 'A', 'L', 'I']
CHANNEL_NAMES = {
    'R': 'rouge', 'G': 'vert', 'B': 'bleu', 'A': 'alpha', 'L': 'gris', 'I': 'indice de palette',
}
TRANSFORMS = ('original', 'inverse', 'channel', 'bitplane', 'alpha_reveal', 'alpha_mask')

_PLANE_LUTS = [[255 if (v >> bit) & 1 else 0 for v in range(256)] for bit in range(8)]


class ViewError(ValueError):
    """Paramètres de vue invalides (message montrable tel quel)."""


@dataclass(frozen=True)
class ViewParams:
    t: str
    c: Optional[str] = None
    bit: Optional[int] = None
    frame: int = 0

    def key(self) -> Tuple[Any, ...]:
        return (self.t, self.c, self.bit, self.frame)

    def to_query(self) -> Dict[str, Any]:
        query: Dict[str, Any] = {'t': self.t}
        if self.c is not None:
            query['c'] = self.c
        if self.bit is not None:
            query['bit'] = self.bit
        return query


def parse_view_params(args: Dict[str, Any]) -> ViewParams:
    t = str(args.get('t') or 'original')
    if t not in TRANSFORMS:
        raise ViewError(f'Transformation inconnue : {t}')
    c = args.get('c')
    c = str(c) if c not in (None, '') else None
    try:
        bit = int(args['bit']) if args.get('bit') not in (None, '') else None
        frame = int(args.get('frame') or 0)
    except (TypeError, ValueError):
        raise ViewError('Paramètres bit/frame invalides')
    return ViewParams(t=t, c=c, bit=bit, frame=frame)


class FrameBands:
    """Canaux d'une frame, chacun sous forme d'images 8 bits ``L`` (octet fort, puis faible en 16 bits)."""

    def __init__(self, display: Image.Image, bands: Dict[str, List[Image.Image]], index_band: bool):
        self.display = display
        """Image affichable (``RGB``, ``RGBA``, ``L`` ou ``LA``), couleurs sur 8 bits."""
        self.bands = bands
        self.has_index = index_band

    @property
    def channels(self) -> List[str]:
        return [c for c in CHANNEL_ORDER if c in self.bands]

    def bits(self, channel: str) -> int:
        return 8 * len(self.bands[channel])

    def has_alpha(self) -> bool:
        return 'A' in self.bands

    def band(self, channel: str) -> Image.Image:
        """Le canal en niveaux de gris (octet fort en 16 bits)."""
        return self.bands[channel][0]

    def plane(self, channel: str, bit: int) -> Image.Image:
        planes = self.bands[channel]
        if len(planes) == 2:
            band = planes[0] if bit >= 8 else planes[1]
            bit %= 8
        else:
            band = planes[0]
        return band.point(_PLANE_LUTS[bit]).convert('1', dither=Image.Dither.NONE)


class WorkshopImage:
    """Une image ouverte dans l'atelier : contexte, frames découpées, avertissements."""

    def __init__(self, raw: bytes, *, source_url: Optional[str] = None, used_original: bool = False):
        self.ctx = ImageContext(raw)
        if self.ctx.open_error:
            raise ViewError(f"Image illisible : {self.ctx.open_error}")
        self.warnings: List[str] = list(hosting_warnings(source_url, self.ctx.format, used_original=used_original))
        self.png16 = None
        if self.ctx.format == 'PNG' and is_png16(self.ctx.structure):
            try:
                self.png16 = decode_png16(raw, self.ctx.structure)
            except Png16Error as exc:
                self.warnings.append(f'PNG à 16 bits par canal lu sur 8 bits seulement ({exc}) : les plans 0 à 7 manquent.')
        if self.ctx.format == 'JPEG':
            self.warnings.append(
                'JPEG : les bits faibles sont brouillés par la compression. '
                'Seul un motif dans les bits forts (plans 7 à 4) peut apparaître.'
            )
        self._frames: Dict[int, FrameBands] = {}

    @property
    def frame_count(self) -> int:
        return self.ctx.frame_count

    def frame(self, index: int = 0) -> FrameBands:
        if not 0 <= index < self.frame_count:
            raise ViewError(f'Frame {index} inexistante (0 à {self.frame_count - 1}).')
        if index not in self._frames:
            self._frames[index] = self._split(index)
        return self._frames[index]

    def _split(self, index: int) -> FrameBands:
        img = self.ctx.native(index)
        if self.png16 is not None and index == 0:
            p16 = self.png16
            bands = {
                ch: [Image.frombytes('L', (p16.width, p16.height), hi), Image.frombytes('L', (p16.width, p16.height), lo)]
                for ch, (hi, lo) in p16.planes.items()
            }
            return FrameBands(_display_from(img), bands, index_band=False)

        mode = img.mode
        if mode in ('I;16', 'I;16L', 'I;16B', 'I;16N'):
            data = img.tobytes()
            big_endian = mode == 'I;16B'
            hi = data[0::2] if big_endian else data[1::2]
            lo = data[1::2] if big_endian else data[0::2]
            bands = {'L': [Image.frombytes('L', img.size, hi), Image.frombytes('L', img.size, lo)]}
            return FrameBands(Image.frombytes('L', img.size, hi), bands, index_band=False)
        if mode == 'P' or mode == 'PA':
            indices = Image.frombytes('L', img.size, img.convert('P').tobytes()) if mode == 'PA' else Image.frombytes('L', img.size, img.tobytes())
            has_alpha = mode == 'PA' or 'transparency' in img.info
            rgba = img.convert('RGBA')
            bands = {ch: [band] for ch, band in zip('RGBA', rgba.split())}
            if not has_alpha:
                del bands['A']
            bands['I'] = [indices]
            return FrameBands(rgba if has_alpha else rgba.convert('RGB'), bands, index_band=True)
        if mode in ('1', 'L'):
            gray = img.convert('L')
            return FrameBands(gray, {'L': [gray]}, index_band=False)
        if mode == 'LA':
            l_band, a_band = img.split()
            return FrameBands(img, {'L': [l_band], 'A': [a_band]}, index_band=False)
        if mode in ('RGB', 'RGBA'):
            return FrameBands(img, {ch: [band] for ch, band in zip(mode, img.split())}, index_band=False)
        # CMYK, YCbCr, I, F… : ramenés à du RGB 8 bits.
        rgb = img.convert('RGB')
        return FrameBands(rgb, {ch: [band] for ch, band in zip('RGB', rgb.split())}, index_band=False)

    # ------------------------------------------------------------------
    # Liste des vues et informations
    # ------------------------------------------------------------------

    def views(self, frame: int = 0) -> List[Dict[str, Any]]:
        """Suite de vues parcourue avec les flèches (ordre de StegSolve)."""
        fb = self.frame(frame)
        out = [
            _view('original', 'Original'),
            _view('inverse', 'Couleurs inversées'),
        ]
        for ch in fb.channels:
            for bit in range(fb.bits(ch) - 1, -1, -1):
                out.append(_view('bitplane', plane_label(ch, bit), c=ch, bit=bit))
        for ch in fb.channels:
            out.append(_view('channel', f'Canal {CHANNEL_NAMES[ch]}', c=ch))
        if fb.has_alpha():
            out.append(_view('alpha_reveal', 'Transparence révélée'))
        return out

    def info(self, frame: int = 0) -> Dict[str, Any]:
        fb = self.frame(frame)
        return {
            'format': self.ctx.format,
            'width': self.ctx.width,
            'height': self.ctx.height,
            'mode': self.ctx.mode,
            'bit_depth': self.ctx.bit_depth,
            'frame_count': self.frame_count,
            'channels': [
                {'id': ch, 'label': CHANNEL_NAMES[ch], 'bits': fb.bits(ch)} for ch in fb.channels
            ],
            'views': self.views(frame),
            'warnings': list(self.warnings),
        }

    # ------------------------------------------------------------------
    # Rendu et inspection
    # ------------------------------------------------------------------

    def render(self, params: ViewParams) -> Image.Image:
        fb = self.frame(params.frame)
        t = params.t
        if t == 'original':
            return fb.display
        if t == 'inverse':
            return _invert(fb.display)
        if t == 'alpha_reveal':
            if not fb.has_alpha():
                raise ViewError("Cette image n'a pas de transparence.")
            return fb.display.convert('L' if fb.display.mode == 'LA' else 'RGB')
        if t == 'alpha_mask':
            if not fb.has_alpha():
                raise ViewError("Cette image n'a pas de transparence.")
            return fb.band('A')
        channel = params.c
        if channel not in fb.bands:
            raise ViewError(f'Canal absent : {channel}')
        if t == 'channel':
            return fb.band(channel)
        bits = fb.bits(channel)
        if params.bit is None or not 0 <= params.bit < bits:
            raise ViewError(f'Plan de bits invalide pour le canal {channel} (0 à {bits - 1}).')
        return fb.plane(channel, params.bit)

    def view_label(self, params: ViewParams) -> str:
        if params.t == 'bitplane' and params.c is not None and params.bit is not None:
            return plane_label(params.c, params.bit)
        if params.t == 'channel' and params.c in CHANNEL_NAMES:
            return f'Canal {CHANNEL_NAMES[params.c]}'
        return {
            'original': 'Original', 'inverse': 'Couleurs inversées',
            'alpha_reveal': 'Transparence révélée', 'alpha_mask': 'Masque de transparence',
        }.get(params.t, params.t)

    def pixel(self, x: int, y: int, frame: int = 0) -> Dict[str, Any]:
        fb = self.frame(frame)
        width, height = fb.display.size
        if not (0 <= x < width and 0 <= y < height):
            raise ViewError(f'Pixel hors de l\'image ({width} × {height}).')
        values = []
        for ch in fb.channels:
            planes = fb.bands[ch]
            value = planes[0].getpixel((x, y))
            if len(planes) == 2:
                value = (value << 8) | planes[1].getpixel((x, y))
            bits = fb.bits(ch)
            values.append({
                'channel': ch,
                'label': CHANNEL_NAMES[ch],
                'value': value,
                'bits': bits,
                'binary': format(value, f'0{bits}b'),
            })
        rgb = fb.display.convert('RGBA').getpixel((x, y))
        return {
            'x': x,
            'y': y,
            'values': values,
            'hex': '#{:02X}{:02X}{:02X}'.format(*rgb[:3]),
            'alpha': rgb[3],
        }


def plane_label(channel: str, bit: int) -> str:
    name = CHANNEL_NAMES.get(channel, channel)
    suffix = ' (bit de poids faible)' if bit == 0 else ''
    return f'Plan {name} {bit}{suffix}'


def _view(t: str, label: str, *, c: Optional[str] = None, bit: Optional[int] = None) -> Dict[str, Any]:
    params = {'t': t}
    if c is not None:
        params['c'] = c
    if bit is not None:
        params['bit'] = bit
    view_id = '-'.join(str(v) for v in (t, c, bit) if v is not None)
    return {'id': view_id, 'label': label, 'params': params}


def _display_from(img: Image.Image) -> Image.Image:
    if img.mode in ('RGB', 'RGBA', 'L', 'LA'):
        return img
    return img.convert('RGBA' if 'A' in img.getbands() else 'RGB')


def _invert(img: Image.Image) -> Image.Image:
    if img.mode == 'RGBA':
        r, g, b, a = img.split()
        inverted = ImageOps.invert(Image.merge('RGB', (r, g, b)))
        return Image.merge('RGBA', (*inverted.split(), a))
    if img.mode == 'LA':
        l_band, a = img.split()
        return Image.merge('LA', (ImageOps.invert(l_band), a))
    return ImageOps.invert(img.convert('RGB') if img.mode not in ('L', 'RGB') else img)


def encode_png(img: Image.Image) -> bytes:
    import io

    buf = io.BytesIO()
    img.save(buf, 'PNG', compress_level=1)
    return buf.getvalue()
