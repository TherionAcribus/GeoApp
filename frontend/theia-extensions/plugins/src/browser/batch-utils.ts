/**
 * Helpers purs de l'exécution groupée de plugins.
 *
 * Fonctions sans état ni effet de bord, extraites du widget batch pour
 * alléger celui-ci et faciliter leur réutilisation.
 */

import { BatchGeocacheContext, BatchGeocacheResult } from './batch-types';

/**
 * Forme minimale d'une géocache cartographique relayée à l'extension zones.
 *
 * Structurellement compatible avec le `MapGeocache` de l'extension zones
 * (que l'extension plugins ne peut pas importer directement).
 */
export interface BatchMapGeocache {
    id: number;
    gc_code: string;
    name: string;
    latitude: number;
    longitude: number;
    cache_type: string;
    difficulty: number;
    terrain: number;
    description: string;
    hint: string;
    waypoints: any[];
}

/**
 * Formate des coordonnées décimales au format géocaching (ex. N 48° 51.402 E 002° 21.048).
 */
export function formatGeocachingCoordinates(lat: number, lon: number): string {
    const latDir = lat >= 0 ? 'N' : 'S';
    const lonDir = lon >= 0 ? 'E' : 'W';

    const absLat = Math.abs(lat);
    const absLon = Math.abs(lon);

    const latDeg = Math.floor(absLat);
    const lonDeg = Math.floor(absLon);

    const latMin = (absLat - latDeg) * 60;
    const lonMin = (absLon - lonDeg) * 60;

    return `${latDir} ${latDeg}° ${latMin.toFixed(3)} ${lonDir} ${String(lonDeg).padStart(3, '0')}° ${lonMin.toFixed(3)}`;
}

/**
 * Indique si le résultat signale une limitation de débit côté site distant.
 */
export function isBatchResultRateLimited(result: BatchGeocacheResult): boolean {
    return !!result.result?.metadata?.site_rate_limited;
}

/**
 * Convertit les géocaches du batch en géocaches cartographiques, en écartant
 * celles sans coordonnées (plutôt que de les dessiner en 0,0 dans le golfe de
 * Guinée).
 */
export function toBatchMapGeocaches(geocaches: BatchGeocacheContext[]): BatchMapGeocache[] {
    return geocaches
        .filter(gc => typeof gc.coordinates?.latitude === 'number' && typeof gc.coordinates?.longitude === 'number')
        .map(gc => ({
            id: gc.id,
            gc_code: gc.gc_code,
            name: gc.name,
            latitude: gc.coordinates!.latitude,
            longitude: gc.coordinates!.longitude,
            cache_type: 'unknown',
            difficulty: gc.difficulty || 1,
            terrain: gc.terrain || 1,
            description: gc.description || '',
            hint: gc.hint || '',
            waypoints: gc.waypoints || []
        }));
}
