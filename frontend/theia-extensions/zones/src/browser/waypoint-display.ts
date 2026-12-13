import type { GeocacheDto, GeocacheWaypoint } from './geocache-details-types';
import { positionsFor, readPosition, type Position } from './coordinate-display';
import { calculateDistance } from './map/map-utils';
import type { MapSearchTarget } from './map/map-geocoding';

/**
 * Position exploitable d'un waypoint : le raw `gc_coords` (formule incluse)
 * est strictement reparsé quand il est présent — jamais de repli sur des
 * numériques potentiellement obsolètes. Sans raw, la paire numérique seule.
 */
export function waypointPosition(w: GeocacheWaypoint): Position | undefined {
    const raw = w.gc_coords?.trim();
    if (raw) {
        return readPosition(undefined, undefined, raw);
    }
    return readPosition(w.latitude, w.longitude);
}

/** Vrai si `text` a la forme stricte d'une paire N… E/W/O… dont les segments
 * contiennent des lettres ou des placeholders — « Suivre le sentier » ou une
 * prose quelconque ne qualifient jamais. */
function looksLikeFormula(text: string): boolean {
    const parts = text.trim().match(
        /^[NS]\s*(\d{1,2}\s*°\s*[\dA-Z_()[\]{}?*+/=.,\s-]+?)\s*,?\s+[EWO]\s*(\d{1,3}\s*°\s*[\dA-Z_()[\]{}?*+/=.,\s-]+)$/i
    );
    return !!parts && /[A-Za-z_?]/.test(parts[1] + parts[2]);
}

/**
 * Formule non résolue portée par le waypoint : le raw s'il est de forme
 * coordonnée avec lettres/placeholders, sinon la note quand aucun raw n'existe.
 * Renvoie `undefined` pour les raws numériques et la prose quelconque.
 */
export function waypointFormula(w: GeocacheWaypoint): string | undefined {
    if (waypointPosition(w)) {
        return undefined;
    }
    const raw = w.gc_coords?.trim();
    if (raw) {
        return looksLikeFormula(raw) ? raw : undefined;
    }
    const note = (w.note_override ?? w.note)?.trim();
    if (note && looksLikeFormula(note)) {
        return note;
    }
    return undefined;
}

export type WaypointGroup = 'parking' | 'stage' | 'finale' | 'personal' | 'autres';

const GROUP_LABELS: Record<WaypointGroup, string> = {
    parking: 'Parking',
    stage: 'Étape',
    finale: 'Finale',
    personal: 'Personnel',
    autres: 'Autres'
};

export const WAYPOINT_GROUP_LABELS = GROUP_LABELS;

/** Libellé précis du type déclaré — conserve le détail (« Étape physique »,
 * « Question »…), avec repli sur le type brut pour les valeurs inconnues. */
export function waypointTypeLabel(w: GeocacheWaypoint): string {
    const t = unaccentedLower((w.type ?? '').trim());
    const known: Record<string, string> = {
        'parking area': 'Parking',
        parking: 'Parking',
        'physical stage': 'Étape physique',
        'virtual stage': 'Étape virtuelle',
        'stage of a multicache': 'Étape',
        'stages of a multicache': 'Étape',
        'question to answer': 'Question',
        etape: 'Étape',
        'final location': 'Finale',
        finale: 'Finale',
        personal: 'Personnel',
        'personal waypoint': 'Waypoint personnel',
        personnel: 'Waypoint personnel',
        'point personnel': 'Point personnel',
        trailhead: 'Départ de sentier',
        'reference point': 'Point de référence'
    };
    return known[t] ?? (w.type?.trim() || 'Autres');
}

const unaccentedLower = (s: string): string =>
    s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

/** Groupe d'affichage issu du type déclaré — jamais inféré du préfixe ou de la note. */
export function waypointGroup(type?: string): WaypointGroup {
    const t = unaccentedLower((type ?? '').trim());
    if (!t) {
        return 'autres';
    }
    if (t === 'parking area' || t === 'parking') {
        return 'parking';
    }
    if (
        t === 'physical stage' || t === 'virtual stage' ||
        t === 'stage of a multicache' || t === 'stages of a multicache' ||
        t === 'question to answer' || t === 'etape'
    ) {
        return 'stage';
    }
    if (t === 'final location' || t === 'finale') {
        return 'finale';
    }
    if (t === 'personal' || t === 'personal waypoint' || t === 'personnel' || t === 'point personnel') {
        return 'personal';
    }
    return 'autres';
}

/**
 * Cible carte regroupée : premier point validé en tête, les autres en
 * `additional`, bbox englobante quand au moins deux points distincts existent.
 */
export function waypointTarget(
    points: Array<{ w: GeocacheWaypoint; position: Position }>
): MapSearchTarget | undefined {
    const first = points[0];
    if (!first) {
        return undefined;
    }
    const labelOf = (w: GeocacheWaypoint): string =>
        [w.prefix, w.name].filter(Boolean).join(' · ') || 'Waypoint';
    const target: MapSearchTarget = {
        latitude: first.position.lat,
        longitude: first.position.lon,
        label: labelOf(first.w),
        additional: points.slice(1).map(({ w, position }) => ({
            latitude: position.lat,
            longitude: position.lon,
            label: labelOf(w)
        }))
    };
    const lats = new Set(points.map(p => p.position.lat));
    const lons = new Set(points.map(p => p.position.lon));
    if (lats.size > 1 || lons.size > 1) {
        target.bbox = [
            Math.min(...points.map(p => p.position.lon)),
            Math.min(...points.map(p => p.position.lat)),
            Math.max(...points.map(p => p.position.lon)),
            Math.max(...points.map(p => p.position.lat))
        ];
    }
    return target;
}

/** Référence des distances affichées : corrigées si présentes, sinon publiées. */
export function waypointDistanceReference(d: GeocacheDto): { position: Position; label: string } | undefined {
    const { corrected, published } = positionsFor(d);
    const position = corrected ?? published;
    if (!position) {
        return undefined;
    }
    return {
        position,
        label: `Distances à vol d’oiseau depuis les coordonnées ${corrected ? 'corrigées' : 'publiées'}`
    };
}

export function waypointDistanceKm(d: GeocacheDto, position: Position): number | undefined {
    const ref = waypointDistanceReference(d);
    if (!ref) {
        return undefined;
    }
    return calculateDistance(ref.position.lon, ref.position.lat, position.lon, position.lat);
}

/** "350 m" sous le kilomètre, sinon "1,25 km". */
export function formatWaypointDistance(km: number): string {
    if (km < 1) {
        return `${Math.round(km * 1000)} m`;
    }
    return `${km.toFixed(2).replace('.', ',')} km`;
}
