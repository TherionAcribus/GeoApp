"""Vues de l'atelier stégano : canaux, plans de bits, transparence (spec § 5.2, lot 2).

Chaque frame est découpée en **canaux** (R, G, B, A, L pour le gris, I pour
les indices de palette), conservés dans leur profondeur réelle : un canal
16 bits garde son octet faible. Les vues sont calculées ici, côté backend,
parce que le ``<canvas>`` du navigateur perd le RVB des pixels transparents
(spec § 2.4).
"""

from __future__ import annotations

import random
import re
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
TRANSFORMS = (
    'original', 'inverse', 'channel', 'bitplane', 'alpha_reveal', 'alpha_mask',
    # Lot 3 : couleurs et palettes.
    'random_colormap', 'palette_index', 'color_isolate', 'index_isolate', 'equalize', 'amplify',
    # Lot 6 : comparaison avec une autre image (``other``), voir ``compare.py``.
    'xor', 'diff', 'overlay',
)
COMPARE_TRANSFORMS = ('xor', 'diff', 'overlay')
MAX_COLOR_TOLERANCE = 32
MAX_AMPLIFY_BITS = 4

_PLANE_LUTS = [[255 if (v >> bit) & 1 else 0 for v in range(256)] for bit in range(8)]
_HEX_RE = re.compile(r'^#?([0-9a-fA-F]{6})$')


class ViewError(ValueError):
    """Paramètres de vue invalides (message montrable tel quel)."""


@dataclass(frozen=True)
class ViewParams:
    t: str
    c: Optional[str] = None
    bit: Optional[int] = None
    frame: int = 0
    color: Optional[str] = None
    """Couleur ``RRGGBB`` (majuscules, sans #) pour ``color_isolate``."""
    tol: Optional[int] = None
    """Écart maximal par composante pour ``color_isolate`` (0 à 32)."""
    seed: Optional[int] = None
    """Tirage de ``random_colormap`` et ``palette_index``."""
    bits: Optional[int] = None
    """Nombre de bits faibles gardés par ``amplify`` (1 à 4)."""
    index: Optional[int] = None
    """Indice de palette pour ``index_isolate``."""
    other: Optional[int] = None
    """Image de la galerie comparée (lot 6)."""
    other_frame: int = 0
    gain: Optional[int] = None
    """Amplification de ``diff`` (sans valeur : écart maximal étiré à 255)."""
    opacity: Optional[int] = None
    """Opacité de la seconde image dans ``overlay`` (0 à 100)."""

    @property
    def is_comparison(self) -> bool:
        return self.t in COMPARE_TRANSFORMS

    def key(self) -> Tuple[Any, ...]:
        return (self.t, self.c, self.bit, self.frame, self.color, self.tol, self.seed, self.bits, self.index,
                self.other, self.other_frame, self.gain, self.opacity)

    def to_query(self) -> Dict[str, Any]:
        query: Dict[str, Any] = {'t': self.t}
        for name in ('c', 'bit', 'color', 'tol', 'seed', 'bits', 'index', 'other', 'gain', 'opacity'):
            value = getattr(self, name)
            if value is not None:
                query[name] = value
        if self.other is not None:
            query['other_frame'] = self.other_frame
        return query


def parse_view_params(args: Dict[str, Any]) -> ViewParams:
    t = str(args.get('t') or 'original')
    if t not in TRANSFORMS:
        raise ViewError(f'Transformation inconnue : {t}')
    c = args.get('c')
    c = str(c) if c not in (None, '') else None

    def int_arg(name: str) -> Optional[int]:
        raw = args.get(name)
        if raw in (None, ''):
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            raise ViewError(f'Paramètre {name} invalide')

    color = args.get('color')
    if color not in (None, ''):
        match = _HEX_RE.match(str(color).strip())
        if not match:
            raise ViewError('Couleur invalide (attendu : RRGGBB en hexadécimal)')
        color = match.group(1).upper()
    else:
        color = None
    params = ViewParams(
        t=t, c=c, bit=int_arg('bit'), frame=int_arg('frame') or 0,
        color=color, tol=int_arg('tol'), seed=int_arg('seed'), bits=int_arg('bits'), index=int_arg('index'),
        other=int_arg('other'), other_frame=int_arg('other_frame') or 0,
        gain=int_arg('gain'), opacity=int_arg('opacity'),
    )
    if params.is_comparison and params.other is None:
        raise ViewError('Image à comparer manquante (paramètre other).')
    return params


class FrameBands:
    """Canaux d'une frame, chacun sous forme d'images 8 bits ``L`` (octet fort, puis faible en 16 bits)."""

    def __init__(self, display: Image.Image, bands: Dict[str, List[Image.Image]], index_band: bool,
                 palette: Optional[List[Tuple[int, int, int]]] = None, palette_alpha: Optional[List[int]] = None):
        self.display = display
        """Image affichable (``RGB``, ``RGBA``, ``L`` ou ``LA``), couleurs sur 8 bits."""
        self.bands = bands
        self.has_index = index_band
        self.palette = palette
        """Entrées de la palette d'origine (image ``P``), dans l'ordre des indices."""
        self.palette_alpha = palette_alpha
        """Opacité de chaque entrée de palette (255 si la palette n'a pas de transparence)."""

    def rgb(self) -> Image.Image:
        """Couleurs de l'image en RGB 8 bits, transparence ignorée."""
        mode = self.display.mode
        if mode == 'RGB':
            return self.display
        if mode == 'RGBA':
            return self.display.convert('RGB')
        return self.display.convert('L').convert('RGB')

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
        self._composited: Dict[int, Image.Image] = {}
        self.color_reports: Dict[int, Dict[str, Any]] = {}
        """Inventaires des couleurs déjà calculés, par frame (voir ``workshop.color_report_for``)."""

    @property
    def frame_count(self) -> int:
        return self.ctx.frame_count

    def frame(self, index: int = 0) -> FrameBands:
        if not 0 <= index < self.frame_count:
            raise ViewError(f'Frame {index} inexistante (0 à {self.frame_count - 1}).')
        if index not in self._frames:
            self._frames[index] = self._split(index)
        return self._frames[index]

    def composited(self, index: int = 0) -> Image.Image:
        """Frame telle qu'elle s'affiche (RGBA 8 bits), pour la comparaison (lot 6).

        Les frames d'un GIF animé sont recomposées comme pendant l'animation :
        une frame est souvent enregistrée rognée sur la zone qui change, et
        décodée seule (``frame``) elle ne se superpose pas pixel à pixel aux autres.
        """
        if index not in self._composited:
            if self.ctx.format == 'GIF' and self.frame_count > 1:
                import io

                if not 0 <= index < self.frame_count:
                    raise ViewError(f'Frame {index} inexistante (0 à {self.frame_count - 1}).')
                with Image.open(io.BytesIO(self.ctx.raw)) as img:
                    img.seek(index)
                    self._composited[index] = img.convert('RGBA')
            else:
                display = self.frame(index).display
                self._composited[index] = display if display.mode == 'RGBA' else display.convert('RGBA')
        return self._composited[index]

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
            palette, palette_alpha = _palette_entries(img)
            return FrameBands(rgba if has_alpha else rgba.convert('RGB'), bands, index_band=True,
                              palette=palette, palette_alpha=palette_alpha)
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
        out.append(_view('random_colormap', 'Palette aléatoire', seed=1))
        if fb.has_index:
            out.append(_view('palette_index', 'Indices de palette', seed=1))
        out.append(_view('equalize', 'Égalisation'))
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

    def render(self, params: ViewParams, other: Optional[Image.Image] = None) -> Image.Image:
        """Vue demandée ; ``other`` est la frame affichée de l'image comparée (lot 6)."""
        if params.is_comparison:
            if other is None:
                raise ViewError('Image à comparer manquante.')
            from .compare import render_comparison

            return render_comparison(self.composited(params.frame), other, params)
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
        if t == 'random_colormap':
            return _random_colormap(fb, params.seed or 1)
        if t == 'palette_index':
            if not fb.has_index:
                raise ViewError("Cette image n'a pas de palette.")
            return _palette_index_view(fb, params.seed or 1)
        if t == 'color_isolate':
            if params.color is None:
                raise ViewError('Couleur à isoler manquante.')
            tol = params.tol or 0
            if not 0 <= tol <= MAX_COLOR_TOLERANCE:
                raise ViewError(f'Tolérance invalide (0 à {MAX_COLOR_TOLERANCE}).')
            return _isolate_color(fb.rgb(), params.color, tol)
        if t == 'index_isolate':
            if not fb.has_index:
                raise ViewError("Cette image n'a pas de palette.")
            if params.index is None or not 0 <= params.index <= 255:
                raise ViewError('Indice de palette invalide (0 à 255).')
            lut = [255 if v == params.index else 0 for v in range(256)]
            return fb.band('I').point(lut).convert('1', dither=Image.Dither.NONE)
        if t == 'equalize':
            return ImageOps.equalize(fb.rgb())
        channel = params.c
        if channel not in fb.bands:
            raise ViewError(f'Canal absent : {channel}')
        if t == 'channel':
            return fb.band(channel)
        if t == 'amplify':
            keep = params.bits or 1
            if not 1 <= keep <= MAX_AMPLIFY_BITS:
                raise ViewError(f'Nombre de bits invalide (1 à {MAX_AMPLIFY_BITS}).')
            mask = (1 << keep) - 1
            band = fb.bands[channel][-1]  # octet faible en 16 bits
            return band.point([(v & mask) * 255 // mask for v in range(256)])
        bits = fb.bits(channel)
        if params.bit is None or not 0 <= params.bit < bits:
            raise ViewError(f'Plan de bits invalide pour le canal {channel} (0 à {bits - 1}).')
        return fb.plane(channel, params.bit)

    def view_label(self, params: ViewParams) -> str:
        if params.t == 'bitplane' and params.c is not None and params.bit is not None:
            return plane_label(params.c, params.bit)
        if params.t == 'channel' and params.c in CHANNEL_NAMES:
            return f'Canal {CHANNEL_NAMES[params.c]}'
        if params.t == 'color_isolate':
            return f'Couleur #{params.color} ± {params.tol or 0}'
        if params.t == 'index_isolate':
            return f'Indice de palette {params.index}'
        if params.t == 'amplify' and params.c in CHANNEL_NAMES:
            keep = params.bits or 1
            return f'Canal {CHANNEL_NAMES[params.c]} amplifié ({keep} bit{"s" if keep > 1 else ""} faible{"s" if keep > 1 else ""})'
        if params.t in ('random_colormap', 'palette_index') and (params.seed or 1) > 1:
            base = 'Palette aléatoire' if params.t == 'random_colormap' else 'Indices de palette'
            return f'{base} (tirage {params.seed})'
        return {
            'original': 'Original', 'inverse': 'Couleurs inversées',
            'alpha_reveal': 'Transparence révélée', 'alpha_mask': 'Masque de transparence',
            'random_colormap': 'Palette aléatoire', 'palette_index': 'Indices de palette',
            'equalize': 'Égalisation',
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


def _view(t: str, label: str, *, c: Optional[str] = None, bit: Optional[int] = None,
          seed: Optional[int] = None) -> Dict[str, Any]:
    params: Dict[str, Any] = {'t': t}
    if c is not None:
        params['c'] = c
    if bit is not None:
        params['bit'] = bit
    if seed is not None:
        params['seed'] = seed
    view_id = '-'.join(str(v) for v in (t, c, bit) if v is not None)
    return {'id': view_id, 'label': label, 'params': params}


# ---------------------------------------------------------------------------
# Couleurs et palettes (lot 3)
# ---------------------------------------------------------------------------

def _palette_entries(img: Image.Image) -> Tuple[List[Tuple[int, int, int]], List[int]]:
    """Entrées RGB de la palette d'une image ``P`` et l'opacité de chacune."""
    raw = img.getpalette() or []
    palette = [tuple(raw[i:i + 3]) for i in range(0, len(raw) - 2, 3)]
    alpha = [255] * len(palette)
    transparency = img.info.get('transparency')
    if isinstance(transparency, int) and 0 <= transparency < len(alpha):
        alpha[transparency] = 0
    elif isinstance(transparency, (bytes, bytearray)):
        for i, value in enumerate(transparency[:len(alpha)]):
            alpha[i] = value
    return palette, alpha  # type: ignore[return-value]


def _random_colormap(fb: FrameBands, seed: int) -> Image.Image:
    """Permutation aléatoire des 256 valeurs de chaque canal (comme StegSolve).

    Deux couleurs qui ne diffèrent que d'un niveau sur un canal prennent des
    teintes sans rapport. Deux entrées de palette **identiques** restent
    identiques : c'est ``palette_index`` qui les distingue.
    """
    rng = random.Random(seed)
    table: List[int] = []
    for _ in range(3):
        values = list(range(256))
        rng.shuffle(values)
        table += values
    return fb.rgb().point(table)


def _palette_index_view(fb: FrameBands, seed: int) -> Image.Image:
    """Une couleur aléatoire bien distincte par **indice** de palette."""
    rng = random.Random(seed)
    palette: List[int] = []
    for _ in range(256):
        palette += [rng.randrange(40, 256), rng.randrange(40, 256), rng.randrange(40, 256)]
        # Une composante sombre garantit des teintes franches, jamais un gris moyen.
        palette[-1 - rng.randrange(3)] = rng.randrange(0, 60)
    indexed = Image.frombytes('P', fb.band('I').size, fb.band('I').tobytes())
    indexed.putpalette(palette)
    return indexed.convert('RGB')


def _isolate_color(rgb: Image.Image, color: str, tol: int) -> Image.Image:
    """Masque blanc des pixels dont chaque composante est à au plus ``tol`` de ``color``."""
    from PIL import ImageChops

    target = [int(color[i:i + 2], 16) for i in (0, 2, 4)]
    masks = [
        band.point([255 if abs(v - t) <= tol else 0 for v in range(256)])
        for band, t in zip(rgb.split(), target)
    ]
    combined = ImageChops.darker(ImageChops.darker(masks[0], masks[1]), masks[2])
    return combined.convert('1', dither=Image.Dither.NONE)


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
