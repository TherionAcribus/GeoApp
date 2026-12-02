import { fromLonLat, toLonLat } from 'ol/proj';
import { Extent } from 'ol/extent';
import { Coordinate } from 'ol/coordinate';

/**
 * Convertit des coordonnées WGS84 (lat, lon) en Web Mercator (EPSG:3857)
 * utilisé par OpenLayers pour l'affichage.
 */
export function lonLatToMapCoordinate(lon: number, lat: number): Coordinate {
    return fromLonLat([lon, lat]);
}

/**
 * Convertit des coordonnées Web Mercator en WGS84 (lat, lon)
 */
export function mapCoordinateToLonLat(coordinate: Coordinate): [number, number] {
    return toLonLat(coordinate) as [number, number];
}

/**
 * Calcule l'étendue (bbox) qui englobe tous les points donnés.
 * La marge d'affichage est appliquée par l'appelant via `padding` de `View.fit`.
 */
export function calculateExtent(coordinates: Coordinate[]): Extent | null {
    if (coordinates.length === 0) {
        return null;
    }

    if (coordinates.length === 1) {
        // Pour un seul point, créer une petite étendue autour
        const [x, y] = coordinates[0];
        const offset = 1000; // ~1km en mètres Web Mercator
        return [x - offset, y - offset, x + offset, y + offset];
    }

    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;

    for (const coord of coordinates) {
        const [x, y] = coord;
        minX = Math.min(minX, x);
        minY = Math.min(minY, y);
        maxX = Math.max(maxX, x);
        maxY = Math.max(maxY, y);
    }

    return [minX, minY, maxX, maxY];
}

/**
 * Convertit des coordonnées décimales au format Geocaching
 * Format: "N 48° 51.396 E 002° 21.132"
 */
export function formatGeocachingCoordinates(lon: number, lat: number): string {
    const formatMinutes = (minutes: number): string => {
        const value = minutes.toFixed(3);
        return minutes < 10 ? `0${value}` : value;
    };

    const latDir = lat >= 0 ? 'N' : 'S';
    const lonDir = lon >= 0 ? 'E' : 'W';
    const absLat = Math.abs(lat);
    const absLon = Math.abs(lon);

    const latDeg = Math.floor(absLat);
    const latMin = formatMinutes((absLat - latDeg) * 60);

    const lonDeg = Math.floor(absLon);
    const lonMin = formatMinutes((absLon - lonDeg) * 60);

    // Formater la longitude avec des zéros devant si nécessaire (ex: 002°)
    const lonDegFormatted = lonDeg.toString().padStart(3, '0');

    return `${latDir} ${latDeg}° ${latMin} ${lonDir} ${lonDegFormatted}° ${lonMin}`;
}

/**
 * Calcule la distance entre deux points en kilomètres (formule Haversine)
 */
export function calculateDistance(lon1: number, lat1: number, lon2: number, lat2: number): number {
    const R = 6371; // Rayon de la Terre en km
    const dLat = toRad(lat2 - lat1);
    const dLon = toRad(lon2 - lon1);
    
    const a = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
              Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) *
              Math.sin(dLon / 2) * Math.sin(dLon / 2);
    
    const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
    return R * c;
}

function toRad(degrees: number): number {
    return degrees * Math.PI / 180;
}


