"""Corpus de référence de la stéganographie (spec § 10).

Chaque cas est généré à l'exécution (graines fixes, petites tailles) : aucun
binaire dans git. Une fonction de cas renvoie ``(octets, attendu)`` ; les
lots suivants ajouteront leurs cas ici (plans de bits, palettes, LSB…).
"""

from __future__ import annotations

import io
import random
import struct
import zipfile
import zlib
from typing import Callable, Dict, Tuple

from PIL import Image, PngImagePlugin

COORDS_TEXT = 'N 48° 51.123 E 002° 17.456'

Case = Tuple[bytes, Dict[str, object]]


def _photo_like(size=(160, 120), seed=1) -> Image.Image:
    """Image en dégradé bruité : plus réaliste qu'un aplat pour la compression."""
    rng = random.Random(seed)
    w, h = size
    img = Image.new('RGB', size)
    img.putdata([
        ((x * 255 // w + rng.randint(-8, 8)) % 256, (y * 255 // h + rng.randint(-8, 8)) % 256, (x + y) % 256)
        for y in range(h) for x in range(w)
    ])
    return img


def png_bytes(img: Image.Image, texts: Dict[str, str] | None = None) -> bytes:
    info = PngImagePlugin.PngInfo()
    for key, value in (texts or {}).items():
        info.add_text(key, value)
    buf = io.BytesIO()
    img.save(buf, 'PNG', pnginfo=info)
    return buf.getvalue()


def jpeg_bytes(img: Image.Image, **kwargs) -> bytes:
    buf = io.BytesIO()
    img.save(buf, 'JPEG', quality=85, **kwargs)
    return buf.getvalue()


def zip_bytes(files: Dict[str, str], password_flag: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    data = bytearray(buf.getvalue())
    if password_flag:
        # Bit « chiffré » posé à la main dans les en-têtes local (+6) et central (+8) :
        # seule la détection du drapeau compte pour le test.
        for magic, flag_offset in ((b'PK\x03\x04', 6), (b'PK\x01\x02', 8)):
            pos = data.find(magic)
            while pos >= 0:
                data[pos + flag_offset] |= 0x01
                pos = data.find(magic, pos + 4)
    return bytes(data)


def png_chunk(ctype: bytes, data: bytes) -> bytes:
    return struct.pack('>I', len(data)) + ctype + data + struct.pack('>I', zlib.crc32(ctype + data) & 0xFFFFFFFF)


def insert_png_chunk(png: bytes, ctype: bytes, data: bytes, *, bad_crc: bool = False) -> bytes:
    """Insère un bloc juste avant IEND."""
    chunk = png_chunk(ctype, data)
    if bad_crc:
        chunk = chunk[:-4] + bytes(b ^ 0xFF for b in chunk[-4:])
    iend = png.rindex(b'IEND') - 4
    return png[:iend] + chunk + png[iend:]


def jpeg_with_segment(jpeg: bytes, marker: int, payload: bytes) -> bytes:
    """Insère un segment APPn juste après SOI."""
    segment = bytes([0xFF, marker]) + struct.pack('>H', len(payload) + 2) + payload
    return jpeg[:2] + segment + jpeg[2:]


def xmp_packet(fields: Dict[str, str]) -> bytes:
    props = ''.join(f'<{k}>{v}</{k}>' for k, v in fields.items())
    return (
        '<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmlns:xmpMM="http://ns.adobe.com/xap/1.0/mm/" '
        'xmlns:geo="http://example.org/geo/" '
        'xmpMM:DocumentID="xmp.did:0123456789abcdef" xmp:CreatorTool="Adobe Photoshop CC">'
        f'{props}<xmp:CreateDate>2020-05-01T10:00:00+02:00</xmp:CreateDate>'
        '</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>'
    ).encode('utf-8')


def iptc_app13(fields: Dict[int, str]) -> bytes:
    iim = b''.join(
        b'\x1c\x02' + bytes([dataset]) + struct.pack('>H', len(value.encode('utf-8'))) + value.encode('utf-8')
        for dataset, value in fields.items()
    )
    resource = b'8BIM' + struct.pack('>H', 0x0404) + b'\x00\x00' + struct.pack('>I', len(iim)) + iim
    if len(iim) & 1:
        resource += b'\x00'
    return b'Photoshop 3.0\x00' + resource


def gif_with_comment(comment: str) -> bytes:
    img = Image.new('P', (20, 10), 1)
    img.putpalette([0, 0, 0, 255, 255, 255] + [0] * (254 * 3))
    buf = io.BytesIO()
    img.save(buf, 'GIF', comment=comment.encode('utf-8'))
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Cas du lot 1
# ---------------------------------------------------------------------------

def case_jpeg_zip() -> Case:
    archive = zip_bytes({'indice.txt': COORDS_TEXT})
    host = jpeg_bytes(_photo_like())
    return host + archive, {'kind': 'embedded_file', 'file_type': 'zip', 'offset': len(host), 'coords': True}


def case_png_trailing_text() -> Case:
    host = png_bytes(_photo_like())
    return host + b'Le coffre est sous le troisieme banc', {'kind': 'trailing_data', 'offset': len(host)}


def case_png_text_coords() -> Case:
    return png_bytes(_photo_like(), {'Comment': COORDS_TEXT}), {'kind': 'metadata_text', 'coords': True}


def case_png_ztxt() -> Case:
    img = _photo_like()
    info = PngImagePlugin.PngInfo()
    info.add_text('Indice', 'Regardez sous la pierre plate', zip=True)
    buf = io.BytesIO()
    img.save(buf, 'PNG', pnginfo=info)
    return buf.getvalue(), {'kind': 'metadata_text', 'text': 'pierre plate'}


def case_png_itxt() -> Case:
    img = _photo_like()
    info = PngImagePlugin.PngInfo()
    info.add_itxt('Description', 'Le trésor est à côté du chêne', lang='fr')
    buf = io.BytesIO()
    img.save(buf, 'PNG', pnginfo=info)
    return buf.getvalue(), {'kind': 'metadata_text', 'text': 'chêne'}


def case_jpeg_comment() -> Case:
    return jpeg_bytes(_photo_like(), comment=b'Cherchez sous le pont de pierre'), {'kind': 'metadata_text', 'text': 'pont de pierre'}


def case_jpeg_xmp() -> Case:
    payload = b'http://ns.adobe.com/xap/1.0/\x00' + xmp_packet({'dc:title': 'Le parc des oiseaux', 'geo:secret': COORDS_TEXT})
    return jpeg_with_segment(jpeg_bytes(_photo_like()), 0xE1, payload), {'kind': 'metadata_text', 'coords': True}


def case_jpeg_iptc() -> Case:
    payload = iptc_app13({120: 'Le code du cadenas est 4521', 80: 'Mystery Owner'})
    return jpeg_with_segment(jpeg_bytes(_photo_like()), 0xED, payload), {'kind': 'metadata_text', 'text': 'cadenas'}


def case_png_private_chunk() -> Case:
    return insert_png_chunk(png_bytes(_photo_like()), b'geOc', COORDS_TEXT.encode('utf-8')), {'kind': 'unknown_block', 'coords': True}


def case_png_zip_in_chunk() -> Case:
    archive = zip_bytes({'a.txt': 'bonjour', 'b.txt': 'monde'})
    return insert_png_chunk(png_bytes(_photo_like()), b'zzZp', archive), {'kind': 'embedded_file', 'file_type': 'zip'}


def case_png_bad_crc() -> Case:
    return insert_png_chunk(png_bytes(_photo_like()), b'tEXt', b'Comment\x00rien', bad_crc=True), {'kind': 'structure_error'}


def case_gif_comment() -> Case:
    return gif_with_comment('Le mot de passe est HIBOU'), {'kind': 'metadata_text', 'text': 'HIBOU'}


def case_png_in_png_trailing() -> Case:
    host = png_bytes(_photo_like())
    hidden = png_bytes(Image.new('RGB', (8, 8), (255, 0, 0)))
    return host + hidden, {'kind': 'embedded_file', 'file_type': 'png', 'offset': len(host)}


def case_encrypted_zip() -> Case:
    host = jpeg_bytes(_photo_like())
    return host + zip_bytes({'final.txt': 'secret'}, password_flag=True), {'kind': 'embedded_file', 'encrypted': True}


HIDDEN_CASES: Dict[str, Callable[[], Case]] = {
    'jpeg_zip': case_jpeg_zip,
    'png_trailing_text': case_png_trailing_text,
    'png_text_coords': case_png_text_coords,
    'png_ztxt': case_png_ztxt,
    'png_itxt': case_png_itxt,
    'jpeg_comment': case_jpeg_comment,
    'jpeg_xmp': case_jpeg_xmp,
    'jpeg_iptc': case_jpeg_iptc,
    'png_private_chunk': case_png_private_chunk,
    'png_zip_in_chunk': case_png_zip_in_chunk,
    'png_bad_crc': case_png_bad_crc,
    'gif_comment': case_gif_comment,
    'png_in_png_trailing': case_png_in_png_trailing,
    'encrypted_zip': case_encrypted_zip,
}


# ---------------------------------------------------------------------------
# Images propres : rien ne doit y être signalé au-dessus du seuil
# ---------------------------------------------------------------------------

def clean_jpeg_with_exif_thumbnail() -> bytes:
    """Photo d'appareil : EXIF avec vignette JPEG, XMP et IPTC techniques."""
    thumb = jpeg_bytes(_photo_like((32, 24), seed=7))
    exif = Image.Exif()
    exif[0x010F] = 'Canon'
    exif[0x0110] = 'Canon EOS 80D'
    exif[0x0131] = 'Adobe Photoshop CC 2019 (Windows)'
    exif_bytes = exif.tobytes()
    photo = jpeg_bytes(_photo_like(seed=3), exif=exif_bytes)
    # Vignette JPEG placée dans un segment EXIF, comme le font les appareils photo.
    photo = jpeg_with_segment(photo, 0xE1, b'Exif\x00\x00' + exif_bytes + thumb)
    xmp = b'http://ns.adobe.com/xap/1.0/\x00' + xmp_packet({})
    return jpeg_with_segment(photo, 0xE1, xmp)


def clean_png_gimp() -> bytes:
    return png_bytes(_photo_like(seed=4), {'Comment': 'Created with GIMP', 'Software': 'GIMP 2.10.36'})


def clean_png_palette() -> bytes:
    img = _photo_like(seed=5).convert('P', palette=Image.Palette.ADAPTIVE, colors=64)
    buf = io.BytesIO()
    img.save(buf, 'PNG', optimize=True)
    return buf.getvalue()


def clean_gif_animated() -> bytes:
    frames = [_photo_like((40, 30), seed=s).convert('P', palette=Image.Palette.ADAPTIVE) for s in range(3)]
    buf = io.BytesIO()
    frames[0].save(buf, 'GIF', save_all=True, append_images=frames[1:], duration=100, loop=0)
    return buf.getvalue()


def clean_png_icc() -> bytes:
    from PIL import ImageCms

    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()
    buf = io.BytesIO()
    _photo_like(seed=6).save(buf, 'PNG', icc_profile=profile, dpi=(300, 300))
    return buf.getvalue()


def clean_jpeg_mpo_trailer() -> bytes:
    """JPEG d'appareil avec segment MPF et image secondaire après EOI."""
    main = jpeg_with_segment(jpeg_bytes(_photo_like(seed=8)), 0xE2, b'MPF\x00' + b'\x00' * 16)
    return main + jpeg_bytes(_photo_like((40, 30), seed=9))


def clean_png_padding() -> bytes:
    return png_bytes(_photo_like(seed=10)) + b'\x00' * 300


CLEAN_CASES: Dict[str, Callable[[], bytes]] = {
    'jpeg_exif_thumbnail': clean_jpeg_with_exif_thumbnail,
    'png_gimp': clean_png_gimp,
    'png_palette': clean_png_palette,
    'gif_animated': clean_gif_animated,
    'png_icc': clean_png_icc,
    'jpeg_mpo_trailer': clean_jpeg_mpo_trailer,
    'png_padding': clean_png_padding,
}


# ---------------------------------------------------------------------------
# Cas du lot 2 : plans de bits et transparence
# ---------------------------------------------------------------------------

def hidden_mask(size=(160, 120), seed=11) -> Image.Image:
    """Masque noir et blanc à cacher : texte et damier, pour un contrôle au pixel près."""
    from PIL import ImageDraw

    mask = Image.new('L', size, 0)
    draw = ImageDraw.Draw(mask)
    draw.text((8, 8), 'N 48 51.123', fill=255)
    draw.text((8, 30), 'E 002 17.456', fill=255)
    rng = random.Random(seed)
    for y in range(60, size[1], 6):
        for x in range(0, size[0], 6):
            if rng.random() < 0.5:
                draw.rectangle((x, y, x + 5, y + 5), fill=255)
    return mask


def hide_in_plane(host: Image.Image, mask: Image.Image, channel: str, bit: int) -> Image.Image:
    """Remplace le bit ``bit`` du canal ``channel`` par le masque (255 → 1)."""
    bands = dict(zip(host.mode, host.split()))
    target = bands[channel].tobytes()
    bits = mask.tobytes()
    clear = ~(1 << bit) & 0xFF
    bands[channel] = Image.frombytes('L', host.size, bytes(
        (v & clear) | ((1 << bit) if m else 0) for v, m in zip(target, bits)
    ))
    return Image.merge(host.mode, [bands[ch] for ch in host.mode])


def case_png_text_in_blue_0() -> Tuple[bytes, Image.Image]:
    mask = hidden_mask()
    return png_bytes(hide_in_plane(_photo_like(), mask, 'B', 0)), mask


def case_png_pattern_in_red_1() -> Tuple[bytes, Image.Image]:
    mask = hidden_mask(seed=12)
    return png_bytes(hide_in_plane(_photo_like(), mask, 'R', 1)), mask


def case_png_text_under_alpha() -> Tuple[bytes, Image.Image]:
    """Texte noir dans le RVB, entièrement transparent : invisible à l'écran."""
    mask = hidden_mask()
    rgb = Image.new('RGB', mask.size, (255, 255, 255))
    rgb.paste((0, 0, 0), mask=mask)
    alpha = Image.new('L', mask.size, 0)
    img = Image.merge('RGBA', (*rgb.split(), alpha))
    return png_bytes(img), mask


def case_png16_message_in_bit0() -> Tuple[bytes, Image.Image]:
    from gc_backend.steganography.png16 import encode_png16

    mask = hidden_mask((40, 30))
    w, h = mask.size
    rng = random.Random(3)
    bits = mask.tobytes()
    samples = {
        'R': [(rng.randrange(65536) & ~1) | (1 if bits[i] else 0) for i in range(w * h)],
        'G': [rng.randrange(65536) for _ in range(w * h)],
        'B': [rng.randrange(65536) for _ in range(w * h)],
    }
    return encode_png16(w, h, ['R', 'G', 'B'], samples, filter_type=4), mask


def case_palette_index_bit0() -> Tuple[bytes, Image.Image]:
    """Palette où les indices 2k et 2k+1 portent la même couleur : le message n'est visible que par les indices."""
    mask = hidden_mask()
    rng = random.Random(4)
    w, h = mask.size
    bits = mask.tobytes()
    indices = bytes((rng.randrange(128) * 2) | (1 if bits[i] else 0) for i in range(w * h))
    img = Image.frombytes('P', (w, h), indices)
    palette = []
    for k in range(128):
        color = [rng.randrange(256) for _ in range(3)]
        palette += color + color
    img.putpalette(palette)
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    return buf.getvalue(), mask


def case_gif_frame_index_bit0() -> Tuple[bytes, Image.Image]:
    """GIF animé : chaque frame a sa propre palette, la 3e cache un message dans ses indices."""
    mask = hidden_mask((60, 40))
    bits = mask.tobytes()
    rng = random.Random(2)
    frames = []
    for f in range(3):
        indices = bytes((rng.randrange(64) * 2) | (1 if (bits[i] and f == 2) else 0) for i in range(60 * 40))
        frame = Image.frombytes('P', (60, 40), indices)
        palette = []
        for _ in range(128):
            color = [rng.randrange(256) for _ in range(3)]
            palette += color + color
        frame.putpalette(palette)
        frames.append(frame)
    buf = io.BytesIO()
    frames[0].save(buf, 'GIF', save_all=True, append_images=frames[1:], optimize=False, disposal=1)
    return buf.getvalue(), mask


# ---------------------------------------------------------------------------
# Cas du lot 3 : couleurs et palettes
# ---------------------------------------------------------------------------

def _text_mask(size=(300, 90), font_size=24) -> Image.Image:
    from PIL import ImageDraw, ImageFont

    mask = Image.new('L', size, 0)
    ImageDraw.Draw(mask).text((10, 10), 'N 48 51.123 E 002', fill=255, font=ImageFont.load_default(size=font_size))
    return mask.point(lambda v: 255 if v >= 128 else 0)


def case_near_white_text() -> Tuple[bytes, Image.Image]:
    """Texte en #FFFFFE sur fond #FFFFFF : invisible à l'écran."""
    mask = _text_mask()
    img = Image.new('RGB', mask.size, (255, 255, 255))
    img.paste((255, 255, 254), mask=mask)
    return png_bytes(img), mask


def case_gif_duplicate_white() -> Tuple[bytes, Image.Image]:
    """GIF : indices 0 et 1 tous deux blancs, le message est écrit avec l'indice 1."""
    from PIL import ImageDraw

    mask = _text_mask()
    indices = Image.new('L', mask.size, 0)
    indices.paste(1, mask=mask)
    ImageDraw.Draw(indices).rectangle((200, 50, 280, 80), outline=2, width=3)  # dessin visible, en noir
    img = Image.frombytes('P', mask.size, indices.tobytes())
    img.putpalette([255, 255, 255, 255, 255, 255, 0, 0, 0] + [0] * (253 * 3))
    buf = io.BytesIO()
    img.save(buf, 'GIF', optimize=False)
    return buf.getvalue(), mask


def case_one_level_zone() -> Tuple[bytes, Image.Image]:
    """Aplat gris 128 avec un texte à 129 sur chaque composante."""
    mask = _text_mask()
    img = Image.new('RGB', mask.size, (128, 128, 128))
    img.paste((129, 129, 129), mask=mask)
    return png_bytes(img), mask


def clean_logo_antialiased() -> bytes:
    """Logo : texte anticrénelé et cercle, des dizaines de nuances presque identiques aux bords."""
    from PIL import ImageDraw, ImageFont

    img = Image.new('RGB', (400, 120), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((10, 10), 'Geocaching Mystery 2026', fill=(20, 40, 160), font=ImageFont.load_default(size=32))
    draw.ellipse((300, 60, 380, 110), outline=(200, 30, 30), width=3)
    return png_bytes(img)


def clean_gradient() -> bytes:
    img = Image.new('RGB', (256, 64))
    img.putdata([(x, x, 255 - x) for y in range(64) for x in range(256)])
    return png_bytes(img)


CLEAN_COLOR_CASES: Dict[str, Callable[[], bytes]] = {
    'logo_antialiased': clean_logo_antialiased,
    'gradient': clean_gradient,
    'png_palette': clean_png_palette,
    'gif_animated': clean_gif_animated,
    'photo': lambda: png_bytes(_photo_like()),
}


def case_antialiased_near_white_text() -> Tuple[bytes, Image.Image]:
    """Texte anticrénelé en #FDFDFD sur blanc : bords en #FEFEFE (deux nuances proches)."""
    from PIL import ImageDraw, ImageFont

    img = Image.new('RGB', (300, 90), (255, 255, 255))
    ImageDraw.Draw(img).text((10, 10), 'N 48 51.123 E 002', fill=(253, 253, 253), font=ImageFont.load_default(size=24))
    mask = img.convert('L').point(lambda v: 255 if v == 253 else 0)
    return png_bytes(img), mask


# ---------------------------------------------------------------------------
# Cas du lot 4 : extraction LSB
# ---------------------------------------------------------------------------

def _payload_bits(payload: bytes, byte_order: str) -> list:
    bits = []
    for byte in payload:
        order = range(7, -1, -1) if byte_order == 'msb' else range(8)
        bits.extend((byte >> i) & 1 for i in order)
    return bits


def embed_lsb(img: Image.Image, payload: bytes, *, channels: str = 'RGB', bits=(0,), bit_order: str = 'msb',
              scan: str = 'rows', x_reverse: bool = False, y_reverse: bool = False, byte_order: str = 'msb',
              offset: int = 0, bit_stream: list | None = None) -> Image.Image:
    """Écrit ``payload`` dans les bits faibles, pixel par pixel, sans aucun raccourci (référence des tests).

    ``channels`` porte sur les bandes de ``img`` (``RGB``, ``RGBA``…) ou ``I`` pour les indices d'une image ``P``.
    """
    width, height = img.size
    if img.mode == 'P':
        bands = {'I': bytearray(img.tobytes())}
    else:
        bands = {name: bytearray(band.tobytes()) for name, band in zip(img.mode, img.split())}
    ordered = sorted(bits, reverse=bit_order == 'msb')
    sources = [(c, b) for c in channels for b in ordered]
    if scan == 'rows':
        coords = [(x, y) for y in range(height) for x in range(width)]
    else:
        coords = [(x, y) for x in range(width) for y in range(height)]
    coords = [(width - 1 - x if x_reverse else x, height - 1 - y if y_reverse else y) for x, y in coords][offset:]
    stream = bit_stream if bit_stream is not None else _payload_bits(payload, byte_order)
    if len(stream) > len(coords) * len(sources):
        raise ValueError('message trop long pour cette image')
    for i, bit_value in enumerate(stream):
        x, y = coords[i // len(sources)]
        channel, bit = sources[i % len(sources)]
        index = y * width + x
        bands[channel][index] = (bands[channel][index] & ~(1 << bit)) | (bit_value << bit)
    if img.mode == 'P':
        out = Image.frombytes('P', img.size, bytes(bands['I']))
        out.putpalette(img.getpalette())
        return out
    return Image.merge(img.mode, [Image.frombytes('L', img.size, bytes(bands[name])) for name in img.mode])


LSB_CASES: Dict[str, Tuple[Dict[str, object], Callable[[], bytes], bytes]] = {}
"""Nom → (paramètres d'extraction, fabrique de l'image, octets attendus)."""


def _lsb_case(name: str, params: Dict[str, object], payload: bytes, *, host=None, expected: bytes | None = None,
              embed: Dict[str, object] | None = None) -> None:
    def build() -> bytes:
        image = host() if host else _photo_like()
        return png_bytes(embed_lsb(image, payload, **(embed or {k: v for k, v in params.items() if k in (
            'channels', 'bits', 'bit_order', 'scan', 'x_reverse', 'y_reverse', 'byte_order', 'offset')})))
    LSB_CASES[name] = (params, build, expected if expected is not None else payload)


_lsb_case('rgb_bit0_coords', {'channels': 'RGB', 'bits': (0,), 'length': 'nul'},
          COORDS_TEXT.encode('utf-8') + b'\x00', expected=COORDS_TEXT.encode('utf-8'))
_lsb_case('bit1_gc6adwa', {'channels': 'RGB', 'bits': (1,), 'length': 'nul'},
          b'Le message est dans le bit 1\x00', expected=b'Le message est dans le bit 1')
_lsb_case('bgr_columns', {'channels': 'BGR', 'bits': (0,), 'scan': 'columns', 'length': 'nul'},
          b'Lecture par colonnes, ordre BGR\x00', expected=b'Lecture par colonnes, ordre BGR')
_lsb_case('reversed_lsb_first', {'channels': 'RGB', 'bits': (0, 1), 'bit_order': 'lsb', 'byte_order': 'lsb',
                                 'x_reverse': True, 'y_reverse': True, 'length': 'nul'},
          b'Deux bits, tout a l\'envers\x00', expected=b'Deux bits, tout a l\'envers')
_lsb_case('u32be_header', {'channels': 'RGB', 'bits': (0,), 'length': 'u32be'},
          (17).to_bytes(4, 'big') + b'Longueur en tete!' + b'suite ignoree', expected=b'Longueur en tete!')
_lsb_case('offset_red_only', {'channels': 'R', 'bits': (0,), 'offset': 100, 'length': 'nul'},
          b'Depart au pixel 100\x00', expected=b'Depart au pixel 100')
_lsb_case('zip_in_lsb', {'channels': 'RGB', 'bits': (0,), 'length': 'none'},
          zip_bytes({'final.txt': COORDS_TEXT}), expected=b'')
_lsb_case('palette_index', {'channels': 'I', 'bits': (0,), 'length': 'nul'},
          b'Message dans les indices\x00', expected=b'Message dans les indices',
          host=lambda: _photo_like(seed=13).convert('P', palette=Image.Palette.ADAPTIVE, colors=200))


def stylesuxx_image(text: str, *, size=(120, 80), seed=21) -> bytes:
    """Image encodée comme le fait Steganography Online : bit 0 effacé partout, puis le message."""
    from gc_backend.steganography.lsb import encode_variable_width

    img = _photo_like(size, seed=seed).convert('RGBA')
    r, g, b, a = img.split()
    cleared = Image.merge('RGBA', [band.point(lambda v: v & 0xFE) for band in (r, g, b)] + [a])
    stream = [int(c) for c in encode_variable_width(text).decode('ascii')]
    return png_bytes(embed_lsb(cleared, b'', channels='RGB', bit_stream=stream))


# ---------------------------------------------------------------------------
# Cas du lot 6 : deux images identiques à un mot près
# ---------------------------------------------------------------------------

def _word_mask(size=(300, 200), at=(150, 120)) -> Image.Image:
    """Masque d'un mot (« MOULIN ») placé en ``at``, sur une image de taille ``size``."""
    from PIL import ImageDraw, ImageFont

    mask = Image.new('L', size, 0)
    ImageDraw.Draw(mask).text(at, 'MOULIN', fill=255, font=ImageFont.load_default(size=20))
    return mask.point(lambda v: 255 if v >= 128 else 0)


def compare_pair_one_word() -> Tuple[bytes, bytes, Image.Image]:
    """Une photo et sa copie où un mot est écrit à +1 niveau sur chaque composante (invisible)."""
    host = _photo_like((300, 200), seed=31)
    mask = _word_mask()
    copy = host.copy()
    bumped = host.point(lambda v: v + 1 if v < 255 else v - 1)
    copy.paste(bumped, mask=mask)
    return png_bytes(host), png_bytes(copy), mask


def compare_gif_two_frames() -> Tuple[bytes, Image.Image]:
    """GIF de deux frames dont la seconde ne diffère que par un mot, en indice de palette voisin.

    Les deux indices portent des couleurs à un niveau d'écart : à l'animation, rien ne bouge.
    """
    mask = _word_mask((160, 120), at=(30, 50))
    palette = []
    for i in range(128):
        gray = 60 + i
        palette += [gray, gray, gray, gray, gray, gray + 1]
    base = Image.new('L', mask.size, 0)
    for y in range(mask.size[1]):
        for x in range(mask.size[0]):
            base.putpixel((x, y), 2 * ((x + 2 * y) % 128))
    second = Image.frombytes('L', mask.size, bytes(
        v + 1 if m else v for v, m in zip(base.tobytes(), mask.tobytes())
    ))
    frames = []
    for indices in (base, second):
        frame = Image.frombytes('P', mask.size, indices.tobytes())
        frame.putpalette(palette)
        frames.append(frame)
    buf = io.BytesIO()
    frames[0].save(buf, 'GIF', save_all=True, append_images=frames[1:], optimize=False, disposal=1, duration=500)
    return buf.getvalue(), mask
