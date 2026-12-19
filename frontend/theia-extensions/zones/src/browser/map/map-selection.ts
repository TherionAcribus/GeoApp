/**
 * Sélection géographique libre (rectangle, polygone, rayon en mètres).
 * Logique pure et testable : les formes rectangle/polygone travaillent en
 * coordonnées projetées Web Mercator (EPSG:3857, comme la vue OpenLayers),
 * le rayon est mesuré en mètres réels sur la sphère WGS84 — jamais en
 * « mètres Mercator » qui dérivent avec la latitude.
 */
import { Coordinate } from 'ol/coordinate';
import { boundingExtent } from 'ol/extent';
import { Polygon } from 'ol/geom';
import { circular, fromExtent } from 'ol/geom/Polygon';
import { getDistance } from 'ol/sphere';
import type { MapGeocache } from './map-layer-manager';
import { lonLatToMapCoordinate, mapCoordinateToLonLat } from './map-utils';

export type SelectionTool = 'rectangle' | 'polygon' | 'radius';

export interface AreaSelection {
    tool: SelectionTool;
    /** Contour projeté (EPSG:3857) ; cercle approximé par un polygone. */
    outline: Polygon;
    /** Centre WGS84 (lon, lat) pour l'outil rayon. */
    center?: Coordinate;
    /** Rayon en mètres réels pour l'outil rayon. */
    radius?: number;
}

export const SELECTION_RADIUS_MIN = 1;
export const SELECTION_RADIUS_MAX = 100000;
export const SELECTION_RADIUS_DEFAULT = 500;

/**
 * Largeur d'un monde projeté (EPSG:3857) : sert à « dérouler » un point de
 * l'autre côté de la ligne de date pour le comparer à un contour local.
 */
const WORLD_WIDTH = 2 * Math.PI * 6378137;

/**
 * Construit une aire de sélection validée, ou undefined si la saisie est
 * insuffisante/incohérente (aire nulle, rayon hors bornes, NaN…).
 */
export function buildSelection(
    tool: SelectionTool,
    points: Coordinate[],
    radius: number
): AreaSelection | undefined {
    if (!points.length || points.some(p => !p.every(Number.isFinite))) {
        return undefined;
    }
    if (tool === 'radius') {
        if (!Number.isFinite(radius) || radius < SELECTION_RADIUS_MIN || radius > SELECTION_RADIUS_MAX) {
            return undefined;
        }
        const center = mapCoordinateToLonLat(points[0]);
        const circle = circular(center, radius, 128).transform('EPSG:4326', 'EPSG:3857') as Polygon;
        // Continuité locale près de la ligne de date : recentrer les x projetés
        // sur le monde du clic évite une boucle qui traverserait l'antiméridien.
        unwrapToWorld(circle, points[0][0]);
        return { tool, center, radius, outline: circle };
    }
    if (points.length < (tool === 'rectangle' ? 2 : 3)) {
        return undefined;
    }
    const normalized = unwrapPoints(points);
    const outline = tool === 'rectangle'
        ? fromExtent(boundingExtent(normalized))
        : new Polygon([[...normalized, normalized[0]]]);
    return outline.getArea() > 0 ? { tool, outline } : undefined;
}

/**
 * Ramène chaque point sur le « monde » du premier point (continuité ligne de
 * date) : un rectangle tracé à travers ±180° reste un rectangle local.
 */
function unwrapPoints(points: Coordinate[]): Coordinate[] {
    const [x0] = points[0];
    return points.map(([x, y]) => {
        const shifted = x - Math.round((x - x0) / WORLD_WIDTH) * WORLD_WIDTH;
        return [shifted, y];
    });
}

function unwrapToWorld(outline: Polygon, referenceX: number): void {
    const ring = outline.getCoordinates()[0].map(c => [c[0], c[1]] as Coordinate);
    const normalized = unwrapPoints(ring);
    // Tous les sommets sur le monde du clic : le cercle reste localement continu.
    const shift = Math.round((normalized[0][0] - referenceX) / WORLD_WIDTH) * WORLD_WIDTH;
    outline.setCoordinates([normalized.map(([x, y]) => [x - shift, y])]);
}

/**
 * Point projeté ramené au voisinage du contour : le x est translaté d'un
 * nombre entier de mondes pour être au plus proche du centre du contour.
 */
function nearestWorldX(x: number, outline: Polygon): number {
    const extent = outline.getExtent();
    const midX = (extent[0] + extent[2]) / 2;
    return x - Math.round((x - midX) / WORLD_WIDTH) * WORLD_WIDTH;
}

/**
 * Filtre les géocaches dont la position courante (corrigée si fournie, sinon
 * publiée) tombe dans l'aire. Bords inclus : bord de polygone, arête et coin
 * de rectangle comptent comme dedans.
 */
export function selectInArea(area: AreaSelection, rows: MapGeocache[]): MapGeocache[] {
    return rows.filter(({ latitude: lat, longitude: lon }) => {
        if (!Number.isFinite(lat) || !Number.isFinite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) {
            return false;
        }
        if (area.center && area.radius !== undefined) {
            return getDistance(area.center, [lon, lat]) <= area.radius + 1e-6;
        }
        const projected = lonLatToMapCoordinate(lon, lat);
        const x = nearestWorldX(projected[0], area.outline);
        const p: Coordinate = [x, projected[1]];
        // Rejet rapide par la boîte englobante avant le test coûteux.
        const ex = area.outline.getExtent();
        if (x < ex[0] - 1e-6 || x > ex[2] + 1e-6 || p[1] < ex[1] - 1e-6 || p[1] > ex[3] + 1e-6) {
            return false;
        }
        if (area.outline.intersectsCoordinate(p)) {
            return true;
        }
        // Frontière incluse : à 1e-6 m près du point le plus proche du contour.
        const closest = area.outline.getClosestPoint(p);
        return Math.abs(closest[0] - p[0]) <= 1e-6 && Math.abs(closest[1] - p[1]) <= 1e-6;
    });
}

/** Rayon affiché en m ou km à 3 décimales maximum (1049 m → « 1,049 km »). */
export function formatSelectionRadius(radius: number): string {
    return radius >= 1000
        ? `${(radius / 1000).toLocaleString('fr-FR', { maximumFractionDigits: 3 })} km`
        : `${radius.toLocaleString('fr-FR', { maximumFractionDigits: 3 })} m`;
}

/** Libellé court de la forme pour le ruban de résultats. */
export function describeSelection(area: AreaSelection): string {
    switch (area.tool) {
        case 'rectangle':
            return 'Rectangle';
        case 'polygon':
            return 'Polygone';
        default:
            return `Rayon ${formatSelectionRadius(area.radius ?? 0)}`;
    }
}
