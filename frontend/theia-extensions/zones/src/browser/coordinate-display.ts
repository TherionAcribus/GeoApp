import type { GeocacheDto } from './geocache-details-types';

export type Position = { lat: number; lon: number };
export type Format = 'dmm' | 'dd' | 'dms';

/** Paire décimale signée : "48.8567, 2.3508" ou "48.8567 2.3508". */
const DECIMAL_PAIR = /^\s*([+-]?\d{1,3}(?:\.\d+)?)\s*[,; ]\s*([+-]?\d{1,3}(?:\.\d+)?)\s*$/;

/** DMM complet et ancré : "N 48° 51,402 E 002° 21,048" (virgule décimale acceptée). */
const RAW_DMM = /^([NS])\s*(\d{1,2})\s*°\s*(\d{1,2}(?:[.,]\d+)?)\s*['′]?\s*,?\s*([EWO])\s*(\d{1,3})\s*°\s*(\d{1,2}(?:[.,]\d+)?)\s*['′]?$/i;

const inBounds = (lat: number, lon: number): boolean => Math.abs(lat) <= 90 && Math.abs(lon) <= 180;

/**
 * Position exploitable pour les calculs : paire numérique valide d'abord,
 * sinon parsing strict du texte brut. Ne jamais utiliser de parseur permissif.
 */
export function readPosition(lat?: number, lon?: number, raw?: string): Position | undefined {
    if (Number.isFinite(lat) && Number.isFinite(lon) && inBounds(lat!, lon!)) {
        return { lat: lat!, lon: lon! };
    }
    const text = raw?.trim();
    if (!text) {
        return undefined;
    }
    const dec = text.match(DECIMAL_PAIR);
    if (dec) {
        const dLat = Number(dec[1]);
        const dLon = Number(dec[2]);
        return inBounds(dLat, dLon) ? { lat: dLat, lon: dLon } : undefined;
    }
    const dmm = text.match(RAW_DMM);
    if (dmm) {
        const latMin = Number(dmm[3].replace(',', '.'));
        const lonMin = Number(dmm[6].replace(',', '.'));
        if (latMin >= 60 || lonMin >= 60) {
            return undefined;
        }
        const dLat = Number(dmm[2]) + latMin / 60;
        const dLon = Number(dmm[5]) + lonMin / 60;
        const p = {
            lat: dmm[1].toUpperCase() === 'S' ? -dLat : dLat,
            lon: dmm[4].toUpperCase() === 'E' ? dLon : -dLon
        };
        return inBounds(p.lat, p.lon) ? p : undefined;
    }
    return undefined;
}

/**
 * Positions à afficher : les corrigées ne viennent que des champs courants ;
 * jamais les originales présentées comme corrigées.
 */
export function positionsFor(d: GeocacheDto): { corrected?: Position; published?: Position } {
    const original = readPosition(d.original_latitude, d.original_longitude, d.original_coordinates_raw);
    const current = readPosition(d.latitude, d.longitude, d.coordinates_raw);
    return {
        corrected: d.is_corrected === true ? current : undefined,
        published: d.is_corrected === true ? original : (current ?? original)
    };
}

function formatSexagesimal(value: number, isLat: boolean, format: 'dmm' | 'dms'): string {
    const hemi = isLat ? (value < 0 ? 'S' : 'N') : (value < 0 ? 'W' : 'E');
    const degPad = isLat ? 2 : 3;
    const scale = format === 'dmm' ? 60000 : 360000;
    const total = Math.round(Math.abs(value) * scale);
    const degrees = Math.floor(total / scale);
    const rest = total % scale;
    const deg = String(degrees).padStart(degPad, '0');
    if (format === 'dmm') {
        const minutes = (rest / 1000).toFixed(3).padStart(6, '0');
        return `${hemi} ${deg}° ${minutes}`;
    }
    const minutes = String(Math.floor(rest / 6000)).padStart(2, '0');
    const seconds = ((rest % 6000) / 100).toFixed(2).padStart(5, '0');
    return `${hemi} ${deg}° ${minutes}′ ${seconds}″`;
}

export function formatPosition(p: Position, format: Format): string {
    if (format === 'dd') {
        return `${p.lat.toFixed(6)}, ${p.lon.toFixed(6)}`;
    }
    return `${formatSexagesimal(p.lat, true, format)} ${formatSexagesimal(p.lon, false, format)}`;
}
