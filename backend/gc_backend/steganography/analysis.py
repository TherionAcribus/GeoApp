"""Analyse d'une image : point d'entrée commun au plugin et aux routes.

Lot 1 : structure du fichier, données ajoutées après la fin, fichiers cachés,
métadonnées en texte libre, blocs inconnus. L'extraction LSB et la recherche
automatique viendront s'ajouter ici (lots 4 et 5).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from . import metadata as meta
from .file_structure import FileStructure, png_chunk_is_standard
from .image_context import ImageContext
from .relevance import COORDINATES_RELEVANCE, text_relevance
from .results import NOTABLE_RELEVANCE, Finding
from .signatures import (
    decode_text,
    describe_zip,
    hex_preview,
    identify,
    label_for,
    preview_of,
    scan,
)
from .source import hosting_warnings

MODES = ('rapide', 'approfondi', 'personnalise')

# Pertinences du lot 1 (spec § 8.3).
EMBEDDED_FILE_RELEVANCE = 85
TRAILING_TEXT_RANGE = (70, 85)
TRAILING_BINARY_RELEVANCE = 60
METADATA_TEXT_RANGE = (60, 80)
UNKNOWN_CHUNK_RANGE = (65, 80)
UNEXPECTED_SEGMENT_RELEVANCE = 60
CRC_ERROR_RELEVANCE = 55
STRUCTURE_ERROR_RELEVANCE = 40

# Segments dont le contenu est déjà lu comme texte de métadonnées : une
# signature XML/HTML qui s'y trouve n'est pas un fichier caché.
_TEXT_METADATA_SEGMENTS = {'tEXt', 'zTXt', 'iTXt', 'COM'}


@dataclass
class ImageAnalysis:
    format: Optional[str]
    width: Optional[int]
    height: Optional[int]
    mode: Optional[str]
    frame_count: int
    bit_depth: Optional[int]
    byte_size: int
    logical_end: int
    trailing_length: int
    analysis_mode: str
    findings: List[Finding] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    """Limites de la source analysée (image recompressée…)."""
    notes: List[str] = field(default_factory=list)
    """Observations sans intérêt pour l'énigme, données pour expliquer (remplissage, photo de smartphone…)."""

    @property
    def best_relevance(self) -> int:
        return max((f.relevance for f in self.findings), default=0)

    @property
    def notable_findings(self) -> List[Finding]:
        return [f for f in self.findings if f.relevance >= NOTABLE_RELEVANCE]

    def to_dict(self) -> Dict[str, Any]:
        return {
            'format': self.format,
            'width': self.width,
            'height': self.height,
            'mode': self.mode,
            'frame_count': self.frame_count,
            'bit_depth': self.bit_depth,
            'byte_size': self.byte_size,
            'logical_end': self.logical_end,
            'trailing_length': self.trailing_length,
            'analysis_mode': self.analysis_mode,
            'best_relevance': self.best_relevance,
            'findings': [f.to_dict() for f in self.findings],
            'warnings': list(self.warnings),
            'notes': list(self.notes),
        }


def analyze_image_bytes(
    raw: bytes,
    *,
    mode: str = 'rapide',
    source_url: Optional[str] = None,
    used_original: bool = False,
    lsb_params: Optional[Any] = None,
) -> ImageAnalysis:
    """Analyse les octets d'une image.

    ``source_url`` est l'URL d'origine de l'image (pour les avertissements
    d'hébergement) ; ``used_original`` indique que la version la plus grande
    a été téléchargée à la place de la version réduite de la galerie.
    ``lsb_params`` (``lsb.LsbParams``) : en mode ``personnalise``, extraction
    LSB avec ces paramètres, même sur un JPEG (spec § 8.2).
    """
    if mode not in MODES:
        mode = 'rapide'
    ctx = ImageContext(raw)
    st = ctx.structure
    result = ImageAnalysis(
        format=ctx.format,
        width=ctx.width,
        height=ctx.height,
        mode=ctx.mode,
        frame_count=ctx.frame_count,
        bit_depth=ctx.bit_depth,
        byte_size=len(raw),
        logical_end=st.logical_end,
        trailing_length=st.trailing_length,
        analysis_mode=mode,
    )

    result.warnings.extend(hosting_warnings(source_url, ctx.format, used_original=used_original))
    if st.format is None and ctx.open_error:
        # Ni structure connue ni image lisible : ce n'est pas une image (lien mort qui renvoie
        # une page HTML, fichier abîmé). Y « trouver » une page cachée serait un faux résultat.
        kind = identify(raw)
        what = f'un fichier {label_for(kind)}' if kind else 'un fichier qui n\'est pas une image'
        result.warnings.append(
            f"Le téléchargement a renvoyé {what} : lien mort ou image déplacée ? Rien n'a été analysé."
        )
        return result
    if st.format is None:
        result.warnings.append(
            "Format de fichier non reconnu : seule la recherche de fichiers cachés a pu être faite."
        )
    if ctx.is_truncated_16bit_color:
        result.notes.append(
            "PNG à 16 bits par canal : décodé sans Pillow (qui ne garde que les 8 bits forts) "
            "pour conserver les bits faibles."
        )
    if ctx.format == 'JPEG':
        result.notes.append(
            "JPEG : la compression brouille les bits faibles des pixels ; l'analyse porte sur "
            "la structure du fichier, les métadonnées et les données ajoutées. L'atelier permet "
            "quand même de regarder les plans forts."
        )

    result.findings.extend(_structure_errors(st))
    result.findings.extend(_trailing_findings(raw, st, result.notes))
    result.findings.extend(_embedded_findings(raw, st))
    result.findings.extend(_metadata_findings(raw, st))
    result.findings.extend(_unknown_block_findings(raw, st))
    if mode == 'personnalise' and lsb_params is not None:
        result.findings.extend(_lsb_findings(raw, lsb_params, result))
    if mode in ('rapide', 'approfondi') and ctx.format != 'JPEG' and ctx.open_error is None:
        result.findings.extend(_pixel_findings(raw, mode, result))
    result.findings.sort(key=lambda f: (-f.relevance, f.offset if f.offset is not None else -1))
    return result


# ---------------------------------------------------------------------------
# Structure
# ---------------------------------------------------------------------------

def _structure_errors(st: FileStructure) -> List[Finding]:
    findings: List[Finding] = []
    crc_errors = [e for e in st.errors if e.startswith('CRC')]
    other_errors = [e for e in st.errors if not e.startswith('CRC')]
    if crc_errors:
        findings.append(Finding(
            kind='structure_error',
            title='Bloc PNG modifié après coup (CRC incorrect)',
            relevance=CRC_ERROR_RELEVANCE,
            detail=(
                "Le contrôle d'intégrité ne correspond pas au contenu : le bloc a été modifié "
                "à la main, ce qui arrive quand on y glisse quelque chose."
            ),
            preview='\n'.join(crc_errors[:5]),
        ))
    if other_errors:
        findings.append(Finding(
            kind='structure_error',
            title='Structure du fichier anormale',
            relevance=STRUCTURE_ERROR_RELEVANCE,
            detail="Le fichier ne suit pas exactement la norme de son format.",
            preview='\n'.join(other_errors[:5]),
        ))
    return findings


# ---------------------------------------------------------------------------
# Données après la fin de l'image
# ---------------------------------------------------------------------------

def _trailing_findings(raw: bytes, st: FileStructure, notes: List[str]) -> List[Finding]:
    length = st.trailing_length
    if length <= 0:
        return []
    data = raw[st.logical_end:]
    if not data.strip(b'\x00'):
        notes.append(f"{length} octet(s) nul(s) après la fin de l'image : simple remplissage.")
        return []

    file_type = identify(data)
    benign = _benign_trailer(raw, st, data, file_type)
    if benign:
        notes.append(benign)
        return []

    if file_type:
        return [_file_finding(
            data, file_type, offset=st.logical_end,
            title=f"{label_for(file_type)} ajoutée après la fin de l'image",
            detail=(
                f"{length} octets suivent la fin normale du fichier. Un logiciel d'images les ignore ; "
                "on peut les extraire pour ouvrir le fichier caché."
            ),
        )]

    text = decode_text(data, min_ratio=0.85)
    if text is not None:
        relevance, coords = text_relevance(text, *TRAILING_TEXT_RANGE)
        return [Finding(
            kind='trailing_data',
            title="Texte ajouté après la fin de l'image",
            relevance=relevance,
            detail=f"{length} octets de texte suivent la fin normale du fichier.",
            preview=preview_of(data),
            offset=st.logical_end,
            length=length,
            coordinates=coords,
        )]

    return [Finding(
        kind='trailing_data',
        title="Données ajoutées après la fin de l'image",
        relevance=TRAILING_BINARY_RELEVANCE,
        detail=(
            f"{length} octets non reconnus suivent la fin normale du fichier "
            "(peut-être chiffrés ou compressés)."
        ),
        preview=hex_preview(data),
        offset=st.logical_end,
        length=length,
    )]


def _benign_trailer(raw: bytes, st: FileStructure, data: bytes, file_type: Optional[str]) -> Optional[str]:
    """Explication d'une donnée de fin de fichier laissée par un appareil, ou ``None``."""
    if st.format != 'JPEG':
        return None
    if file_type == 'jpeg' and any(s.info.get('identifier') == 'MPF' for s in st.segments):
        return "Image secondaire après la fin du JPEG (format MPO d'appareil photo) : normal."
    head = raw[:st.logical_end]
    if file_type == 'mp4' and (b'MotionPhoto' in head or b'MicroVideo' in head):
        return "Vidéo courte après la fin du JPEG (photo animée de smartphone) : normal."
    if data.endswith(b'SEFT') or b'SEFH' in data[:64]:
        return "Bloc Samsung après la fin du JPEG (informations de l'appareil) : normal."
    return None


# ---------------------------------------------------------------------------
# Fichiers cachés à l'intérieur de l'image
# ---------------------------------------------------------------------------

def _embedded_findings(raw: bytes, st: FileStructure) -> List[Finding]:
    hits = scan(raw, 1, st.logical_end, strong_only=True)
    weak = [h for h in scan(raw, 1, st.logical_end) if not h.strong]
    for hit in weak:
        seg = st.segment_at(hit.offset)
        if seg is not None and not seg.pixel_data:
            hits.append(hit)
    # Fichiers glissés au milieu des données de fin (au-delà de leur début).
    if st.trailing_length > 1:
        hits += scan(raw, st.logical_end + 1, len(raw), strong_only=True)

    findings: List[Finding] = []
    seen_offsets = set()
    for hit in sorted(hits, key=lambda h: h.offset):
        if hit.offset in seen_offsets:
            continue
        seen_offsets.add(hit.offset)
        seg = st.segment_at(hit.offset)
        if _expected_signature(st, seg, hit.file_type):
            continue
        if seg is not None and hit.offset >= st.logical_end:
            seg = None
        end = seg.end if seg is not None else len(raw)
        where = f"dans le bloc {seg.name}" if seg is not None else "dans les données ajoutées"
        findings.append(_file_finding(
            raw[hit.offset:end], hit.file_type, offset=hit.offset,
            title=f"{label_for(hit.file_type)} cachée {where}",
            detail=f"Signature trouvée à l'octet {hit.offset}, à l'intérieur de l'image.",
        ))
    return findings


def _expected_signature(st: FileStructure, seg, file_type: str) -> bool:
    """Signature attendue à cet endroit (vignette EXIF, XMP…), donc pas un indice."""
    if seg is None:
        return False
    ident = seg.info.get('identifier') or ''
    if file_type == 'jpeg' and seg.name in ('APP1', 'APP13', 'APP2') and ident in ('Exif', 'Photoshop 3.0', 'MPF', 'FPXR'):
        return True  # vignette d'aperçu
    if file_type in ('xml', 'html') and (seg.name in _TEXT_METADATA_SEGMENTS or ident.startswith('http://ns.adobe.com/')):
        return True  # déjà lu par l'analyse des métadonnées
    if st.format == 'GIF' and seg.name in ('comment', 'application'):
        return file_type in ('xml', 'html')
    return False


def _file_finding(data: bytes, file_type: str, *, offset: int, title: str, detail: str) -> Finding:
    relevance = EMBEDDED_FILE_RELEVANCE
    preview = hex_preview(data)
    coords = None
    extra: Dict[str, Any] = {}
    if file_type == 'zip':
        info = describe_zip(data)
        if info:
            extra['zip'] = info
            names = ', '.join(e['name'] for e in info['entries'][:5])
            title += f" ({info['entry_count']} fichier(s){', protégée par mot de passe' if info['encrypted'] else ''})"
            preview = names
            text_preview = info.get('text_preview')
            if text_preview:
                preview += f"\n--- {text_preview['name']} ---\n{text_preview['text'][:1500]}"
                found_relevance, coords = text_relevance(text_preview['text'], EMBEDDED_FILE_RELEVANCE, EMBEDDED_FILE_RELEVANCE)
                relevance = max(relevance, found_relevance)
    elif file_type in ('xml', 'html'):
        preview = preview_of(data)
        found_relevance, coords = text_relevance(preview, EMBEDDED_FILE_RELEVANCE, EMBEDDED_FILE_RELEVANCE)
        relevance = max(relevance, found_relevance)
    return Finding(
        kind='embedded_file',
        title=title,
        relevance=relevance,
        detail=detail,
        preview=preview,
        offset=offset,
        length=len(data),
        file_type=file_type,
        coordinates=coords,
        data=extra,
    )


# ---------------------------------------------------------------------------
# Métadonnées et blocs inconnus
# ---------------------------------------------------------------------------

def _metadata_findings(raw: bytes, st: FileStructure) -> List[Finding]:
    findings: List[Finding] = []
    for item in meta.extract_texts(raw, st):
        relevance, coords = text_relevance(item.text, *METADATA_TEXT_RANGE)
        text = item.text.strip()
        findings.append(Finding(
            kind='metadata_text',
            title=f"Texte dans les métadonnées ({item.source} · {item.key})",
            relevance=relevance,
            detail="Texte libre écrit dans le fichier, invisible à l'affichage de l'image.",
            preview=text[:2000] + ('…' if len(text) > 2000 else ''),
            offset=item.offset,
            length=item.length,
            coordinates=coords,
            data={'source': item.source, 'key': item.key},
        ))
    return findings


def _unknown_block_findings(raw: bytes, st: FileStructure) -> List[Finding]:
    findings: List[Finding] = []
    if st.format == 'PNG':
        for seg in st.segments:
            if png_chunk_is_standard(seg.name):
                continue
            findings.append(_block_finding(
                raw, seg, UNKNOWN_CHUNK_RANGE,
                title=f"Bloc PNG inconnu « {seg.name} »",
                detail="Bloc ignoré par les logiciels d'images, qui ne correspond à aucun logiciel connu.",
            ))
    elif st.format == 'JPEG':
        for seg in meta.unexpected_app_segments(st):
            ident = seg.info.get('identifier') or 'sans identifiant'
            findings.append(_block_finding(
                raw, seg, (UNEXPECTED_SEGMENT_RELEVANCE, UNKNOWN_CHUNK_RANGE[1]),
                title=f"Segment JPEG inhabituel {seg.name} ({ident})",
                detail="Segment de données annexes qui ne correspond à aucun logiciel connu.",
            ))
    elif st.format == 'GIF':
        for seg in meta.unexpected_gif_applications(st):
            findings.append(_block_finding(
                raw, seg, (UNEXPECTED_SEGMENT_RELEVANCE, UNKNOWN_CHUNK_RANGE[1]),
                title=f"Extension GIF inhabituelle « {seg.info.get('application', '?')} »",
                detail="Extension d'application qui ne correspond à aucun logiciel connu.",
            ))
    return findings


def _block_finding(raw: bytes, seg, relevance_range, *, title: str, detail: str) -> Finding:
    data = raw[seg.data_offset:seg.data_offset + seg.data_length]
    if isinstance(seg.info.get('payload'), (bytes, bytearray)):
        data = bytes(seg.info['payload'])
    text = decode_text(data, min_ratio=0.85)
    coords = None
    relevance = relevance_range[0]
    if text is not None:
        relevance, coords = text_relevance(text, *relevance_range)
    return Finding(
        kind='unknown_block',
        title=title,
        relevance=relevance if coords is None else COORDINATES_RELEVANCE,
        detail=detail,
        preview=preview_of(data),
        offset=seg.offset,
        length=seg.length,
        coordinates=coords,
        data={'block': seg.name},
    )


# ---------------------------------------------------------------------------
# Extraction LSB (mode personnalisé, lot 4)
# ---------------------------------------------------------------------------

LSB_TEXT_RANGE = (40, 85)


def _lsb_findings(raw: bytes, params: Any, result: ImageAnalysis) -> List[Finding]:
    from .lsb import LsbError, extract
    from .transforms import ViewError, WorkshopImage

    try:
        extraction = extract(WorkshopImage(raw).frame(params.frame), params)
    except (LsbError, ViewError) as exc:
        result.warnings.append(f'Extraction LSB impossible : {exc}')
        return []
    result.warnings.extend(extraction.warnings)
    label = params.describe()
    from .search import _params_dict

    lsb = _params_dict(params)
    if extraction.file_type:
        finding = _file_finding(
            extraction.data, extraction.file_type, offset=None,
            title=f'{label_for(extraction.file_type)} extraite des bits faibles ({label})',
            detail=f'{len(extraction.data)} octets lus dans les bits faibles des pixels.',
        )
        finding.data['lsb'] = lsb
        return [finding]
    text = (extraction.text or '').strip()
    if len(text) < 4:
        result.notes.append(f'Bits faibles ({label}) : aucun texte lisible.')
        return []
    relevance, coords = text_relevance(text, *LSB_TEXT_RANGE)
    return [Finding(
        kind='lsb_text',
        title=f'Texte extrait des bits faibles ({label})',
        relevance=relevance,
        detail=f'{len(text)} caractères lus dans les bits faibles des pixels.',
        preview=text[:2000] + ('…' if len(text) > 2000 else ''),
        coordinates=coords,
        data={'params': label, 'lsb': lsb},
    )]


# ---------------------------------------------------------------------------
# Analyse automatique des pixels (modes rapide et approfondi, lot 5)
# ---------------------------------------------------------------------------

COLOR_ANOMALY_RELEVANCE = 55


def _pixel_findings(raw: bytes, mode: str, result: ImageAnalysis) -> List[Finding]:
    from .colors import color_report
    from .search import (
        PLANE_RELEVANCE,
        QR_RELEVANCE,
        SIGNATURE_RELEVANCE,
        frames_to_search,
        search_frame,
    )
    from .transforms import ViewError, WorkshopImage

    try:
        workshop = WorkshopImage(raw)
    except (ViewError, ValueError) as exc:
        result.warnings.append(f'Pixels illisibles : {exc}')
        return []

    findings: List[Finding] = []
    frames = list(frames_to_search(workshop.frame_count, mode))
    if workshop.frame_count > len(frames):
        result.notes.append(
            f'{workshop.frame_count} frames : seule{"s" if len(frames) > 1 else ""} '
            f'{"les " + str(len(frames)) + " premières ont été analysées" if len(frames) > 1 else "la première a été analysée"}'
            + (' (mode Approfondi pour les 8 premières).' if mode == 'rapide' else '.')
        )
    for frame in frames:
        try:
            fb = workshop.frame(frame)
        except (ViewError, ValueError) as exc:
            result.warnings.append(f'Frame {frame + 1} illisible : {exc}')
            continue
        where = f' — frame {frame + 1}' if workshop.frame_count > 1 else ''
        for hit in search_frame(fb, mode):
            finding = _hit_finding(hit, where, QR_RELEVANCE, PLANE_RELEVANCE, SIGNATURE_RELEVANCE)
            if finding is not None:
                if hit.params is not None:
                    finding.data.setdefault('lsb', {**hit.params, 'frame': frame})
                findings.append(finding)
        if frame == 0:
            alerts = color_report(fb)['alerts']
            if alerts:
                findings.append(Finding(
                    kind='color_anomaly',
                    title=f'Couleurs suspectes{where}',
                    relevance=COLOR_ANOMALY_RELEVANCE,
                    detail="Couleurs presque identiques ou doublons de palette : ouvrez l'atelier, onglet Couleurs.",
                    preview='\n'.join(alerts[:10]),
                    data={'alerts': alerts[:20]},
                ))
    return findings


def _hit_finding(hit, where: str, qr_relevance: int, plane_relevance: int, signature_relevance: int) -> Optional[Finding]:
    if hit.kind == 'lsb_file':
        return _file_finding(
            hit.data, hit.file_type, offset=None,
            title=f'{label_for(hit.file_type)} cachée dans les bits faibles ({hit.label}){where}',
            detail=f'{len(hit.data)} octets lus dans les bits faibles des pixels.',
        )
    if hit.kind == 'lsb_text':
        text = hit.text or ''
        floor = 50 if len(text) >= 16 else 40
        relevance, coords = text_relevance(text, floor, floor + 30)
        detail = f'{len(text)} caractères lus dans les bits faibles des pixels.'
        signature = hit.extra.get('stylesuxx_signature')
        if signature:
            detail += ' Le bit 0 est effacé sur tout le reste de l\'image : signature de Steganography Online.'
        return Finding(
            kind='lsb_text',
            title=f'Texte caché dans les bits faibles ({hit.label}){where}',
            relevance=relevance,
            detail=detail,
            preview=text[:2000] + ('…' if len(text) > 2000 else ''),
            coordinates=coords,
            data={'params': hit.label},
        )
    if hit.kind == 'qr_code':
        relevance, coords = text_relevance(hit.text or '', qr_relevance, qr_relevance)
        return Finding(
            kind='qr_code',
            title=f'QR code dans le {hit.label}{where}',
            relevance=max(relevance, qr_relevance),
            detail="QR code invisible sur l'image, lu dans un plan de bits.",
            preview=hit.text or '',
            coordinates=coords,
            data=dict(hit.extra),
        )
    if hit.kind == 'structured_plane':
        return Finding(
            kind='structured_plane',
            title=f'Dessin possible dans le {hit.label}{where}',
            relevance=plane_relevance,
            detail=(
                f"Ce plan est plus régulier que le plan au-dessus de lui ({int(hit.extra['same'] * 100)} % de pixels "
                f"identiques à leur voisin, contre {int(hit.extra['same_above'] * 100)} %) : ouvrez l'atelier sur ce plan."
            ),
            data=dict(hit.extra),
        )
    if hit.kind == 'hidden_under_alpha':
        colors = hit.extra.get('colors')
        return Finding(
            kind='hidden_under_alpha',
            title=f'Couleurs cachées sous les pixels transparents{where}',
            relevance=plane_relevance,
            detail=(
                f"{hit.extra['transparent_pixels']} pixels totalement transparents portent "
                + (f'{colors} couleurs' if colors else 'une image entière')
                + " : ouvrez l'atelier, vue « Transparence révélée »."
            ),
            data=dict(hit.extra),
        )
    if hit.kind == 'stylesuxx_signature':
        bits = hit.extra['message_bits']
        return Finding(
            kind='stylesuxx_signature',
            title='Bit 0 effacé sur toute l\'image sauf au début',
            relevance=signature_relevance,
            detail=(
                f'Seuls les {bits} premiers bits faibles de R, G, B ne sont pas nuls : signature de '
                'Steganography Online (stylesuxx), qui efface tout avant d\'écrire. Essayez le préréglage '
                'dans l\'atelier, onglet Extraction.'
            ),
            data=dict(hit.extra),
        )
    return None
