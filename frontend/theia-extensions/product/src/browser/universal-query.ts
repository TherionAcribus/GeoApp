/**
 * Helpers purs pour la palette de recherche universelle : parsing de
 * coordonnées (DD / DMM) et normalisation des codes GC / URLs geocaching.com.
 * Aucun appel réseau ici.
 */

export interface ParsedPosition {
    latitude: number;
    longitude: number;
}

/**
 * Paire DD « 48.8566, 2.3522 » / « -33.2 151.1 » / notation française
 * « 48,8566 ; 2,3522 » ou « 48,8566 2,3522 ».
 * Groupes : deg lat, dec lat, deg lon, dec lon.
 */
const DD_RE = /^\s*(-?\d{1,2}(?:[.,]\d+)?)\s*[,; ]\s*(-?\d{1,3}(?:[.,]\d+)?)\s*$/;

/**
 * DMM « N 48° 51.402 E 002° 21.048 » (S/E/W/O, décimales à virgule,
 * apostrophe optionnelle). Exige un ° ou un espace entre degrés et minutes
 * pour ne pas rabattre des minutes invalides sur les degrés.
 */
const DMM_RE = /^\s*([NSns])\s*(\d{1,2})\s*(?:°\s*|\s+)([0-5]?\d(?:[.,]\d+)?)\s*['′]?\s*[,; ]\s*([EWOewo])\s*(\d{1,3})\s*(?:°\s*|\s+)([0-5]?\d(?:[.,]\d+)?)\s*['′]?\s*$/;

const NUM_RE = /^-?\d{1,3}(?:[.,]\d+)?$/;

function toFloat(text: string): number {
    return parseFloat(text.replace(',', '.'));
}

/**
 * Analyse une position complète (chaîne entière ancrée). Retourne undefined
 * pour toute saisie partielle, hors bornes ou non numérique (adresses, etc.).
 */
export function parsePosition(text: string): ParsedPosition | undefined {
    const trimmed = text.trim();
    if (!trimmed) {
        return undefined;
    }

    const dmm = DMM_RE.exec(trimmed);
    if (dmm) {
        const latDeg = parseInt(dmm[2], 10);
        const latMin = toFloat(dmm[3]);
        const lonDeg = parseInt(dmm[5], 10);
        const lonMin = toFloat(dmm[6]);
        if (latMin >= 60 || lonMin >= 60) {
            return undefined;
        }
        const lat = latDeg + latMin / 60;
        const lon = lonDeg + lonMin / 60;
        const latitude = lat * (/^[Ss]$/.test(dmm[1]) ? -1 : 1);
        const longitude = lon * (/^[WwOo]$/.test(dmm[4]) ? -1 : 1);
        if (Math.abs(latitude) > 90 || Math.abs(longitude) > 180) {
            return undefined;
        }
        return { latitude, longitude };
    }

    const dd = DD_RE.exec(trimmed);
    if (dd) {
        const latText = dd[1];
        const lonText = dd[2];
        // Refuse anything non-numeric (regex already guarantees, extra guard).
        if (!NUM_RE.test(latText) || !NUM_RE.test(lonText)) {
            return undefined;
        }
        const latitude = toFloat(latText);
        const longitude = toFloat(lonText);
        if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) {
            return undefined;
        }
        if (Math.abs(latitude) > 90 || Math.abs(longitude) > 180) {
            return undefined;
        }
        return { latitude, longitude };
    }

    return undefined;
}

const GC_CODE_RE = /\b(GC[A-Z0-9]+)\b/i;
const GC_URL_RE = /geocaching\.com\/(?:geocache\/|seek\/cache_details\.aspx\?wp=)(GC[A-Z0-9]+)/i;
const COORD_INFO_RE = /coord\.info\/(GC[A-Z0-9]+)/i;

/**
 * Extrait un code GC exact depuis une URL coord.info / geocaching.com ou une
 * saisie directe (« gc123 », «Voir GC1ABC»). Sinon retourne le texte trimé.
 */
export function normalizeQuery(text: string): string {
    const trimmed = text.trim();
    const coord = COORD_INFO_RE.exec(trimmed);
    if (coord) {
        return coord[1].toUpperCase();
    }
    const url = GC_URL_RE.exec(trimmed);
    if (url) {
        return url[1].toUpperCase();
    }
    const plain = GC_CODE_RE.exec(trimmed);
    if (plain && /^GC/i.test(plain[1])) {
        return plain[1].toUpperCase();
    }
    return trimmed;
}
