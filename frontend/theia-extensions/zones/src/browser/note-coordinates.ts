/**
 * Détection de coordonnées GPS dans le texte des notes.
 *
 * Volontairement limitée aux formats à signature explicite — DDM et DMS avec
 * directions cardinales (ce que les géocacheurs écrivent réellement dans une
 * note). Les formats numériques purs sont exclus : dans un carnet plein de
 * calculs, ils produiraient des faux positifs partout. Le backend dispose de
 * détecteurs bien plus riches (coordinates_detection.py) pour le solver ; ici
 * la priorité est la précision, pas le rappel, et la détection doit être
 * synchrone pour le rendu.
 */

export interface NoteCoordinate {
    /** Bornes dans le texte source. */
    start: number;
    end: number;
    /** Texte exact tel qu'écrit dans la note. */
    raw: string;
    latitude: number;
    longitude: number;
}

// N 48° 51.123 E 2° 20.456 — variantes acceptées : « N: », « N= », º,
// virgule décimale, apostrophe finale optionnelle, séparateur virgule/espaces.
const DDM_PAIR_RE = new RegExp(
    '([NS])[:=]?\\s*(\\d{1,2})\\s*[°º]\\s*(\\d{1,2}(?:[.,]\\d+)?)[\'’′"]?\\s*' +
    '[,\\s]\\s*' +
    '([EW])[:=]?\\s*(\\d{1,3})\\s*[°º]\\s*(\\d{1,2}(?:[.,]\\d+)?)[\'’′"]?',
    'gi'
);

// N 48° 51' 23.5" E 2° 20' 15"
const DMS_PAIR_RE = new RegExp(
    '([NS])[:=]?\\s*(\\d{1,2})\\s*[°º]\\s*(\\d{1,2})[\'’′]\\s*(\\d{1,2}(?:[.,]\\d+)?)["″]?\\s*' +
    '[,\\s]\\s*' +
    '([EW])[:=]?\\s*(\\d{1,3})\\s*[°º]\\s*(\\d{1,2})[\'’′]\\s*(\\d{1,2}(?:[.,]\\d+)?)["″]?',
    'gi'
);

function parseNum(value: string): number {
    return parseFloat(value.replace(',', '.'));
}

function toDecimal(deg: number, minutesTotal: number, negative: boolean): number {
    const value = deg + minutesTotal / 60;
    return (negative ? -1 : 1) * Math.round(value * 1e8) / 1e8;
}

function validComponent(deg: number, degMax: number, min: number, sec: number): boolean {
    return deg <= degMax && min < 60 && sec < 60;
}

interface ParsedHalf {
    dir: string;
    deg: number;
    min: number;
    sec: number;
}

function halfToDecimal(half: ParsedHalf, degMax: number, negativeDirs: string): number | undefined {
    if (!validComponent(half.deg, degMax, half.min, half.sec)) {
        return undefined;
    }
    const totalMinutes = half.min + half.sec / 60;
    return toDecimal(half.deg, totalMinutes, negativeDirs.includes(half.dir));
}

/** Détecte les coordonnées dans un texte, dans l'ordre d'apparition. */
export function findNoteCoordinates(text: string): NoteCoordinate[] {
    const source = text || '';
    const results: NoteCoordinate[] = [];
    const occupied: Array<[number, number]> = [];

    const isFree = (start: number, end: number): boolean =>
        occupied.every(([s, e]) => end <= s || start >= e);

    // DMS d'abord : la forme la plus longue gagne, sinon les chiffres d'une
    // chaîne DMS pourraient être partiellement capturés par le motif DDM.
    const patterns: Array<{ re: RegExp; isDms: boolean }> = [
        { re: DMS_PAIR_RE, isDms: true },
        { re: DDM_PAIR_RE, isDms: false },
    ];

    for (const { re, isDms } of patterns) {
        re.lastIndex = 0;
        let match: RegExpExecArray | null;
        while ((match = re.exec(source)) !== null) {
            const lat: ParsedHalf = {
                dir: match[1].toUpperCase(),
                deg: parseInt(match[2], 10),
                min: parseNum(match[3]),
                sec: isDms ? parseNum(match[4]) : 0,
            };
            const lon: ParsedHalf = isDms
                ? { dir: match[5].toUpperCase(), deg: parseInt(match[6], 10), min: parseNum(match[7]), sec: parseNum(match[8]) }
                : { dir: match[4].toUpperCase(), deg: parseInt(match[5], 10), min: parseNum(match[6]), sec: 0 };

            const latitude = halfToDecimal(lat, 90, 'S');
            const longitude = halfToDecimal(lon, 180, 'W');
            if (latitude === undefined || longitude === undefined) {
                continue;
            }
            const start = match.index;
            const end = start + match[0].length;
            if (!isFree(start, end)) {
                continue;
            }
            occupied.push([start, end]);
            results.push({ start, end, raw: match[0], latitude, longitude });
        }
    }

    return results.sort((a, b) => a.start - b.start);
}

function formatDdmHalf(decimal: number, positiveDir: string, negativeDir: string): string {
    const abs = Math.abs(decimal);
    let deg = Math.floor(abs);
    // 3 décimales de minute : la précision conventionnelle du geocaching.
    let minutes = Math.round((abs - deg) * 60 * 1000) / 1000;
    if (minutes >= 60) {
        // Report sur le degré quand l'arrondi atteint 60.000'.
        minutes = 0;
        deg += 1;
    }
    // Minutes paddées sur deux chiffres : la convention d'écriture geocaching.
    const minutesText = minutes.toFixed(3).padStart(6, '0');
    return `${decimal < 0 ? negativeDir : positiveDir} ${deg}° ${minutesText}'`;
}

/**
 * Formate des coordonnées décimales en DDM canonique
 * (« N 48° 51.123' E 2° 20.456' ») — le format strict accepté par le backend
 * pour les waypoints et coordonnées corrigées. La forme écrite dans la note
 * (DMS, variantes) est normalisée plutôt que transmise telle quelle.
 */
export function formatDdmCoordinate(latitude: number, longitude: number): string {
    return `${formatDdmHalf(latitude, 'N', 'S')} ${formatDdmHalf(longitude, 'E', 'W')}`;
}
