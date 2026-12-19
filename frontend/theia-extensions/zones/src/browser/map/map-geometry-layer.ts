/**
 * Rendu de l'atelier « Mesurer et construire » : une couche dédiée (zIndex 8,
 * sous le croquis de sélection) par carte. Toutes les features portent
 * `AREA_OVERLAY_KEY` pour être ignorées par les hit-tests de la carte.
 * Aucun calcul n'est fait ici : les résultats viennent de `solveGeometry`.
 */
import Feature from 'ol/Feature';
import { Coordinate } from 'ol/coordinate';
import { Geometry, LineString, Point, Polygon } from 'ol/geom';
import { circular } from 'ol/geom/Polygon';
import { Fill, Stroke, Style, Circle as CircleStyle, Text } from 'ol/style';
import VectorSource from 'ol/source/Vector';
import type { Position } from '../coordinate-display';
import type { GeometrySpec, GeometryResult } from './map-geometry';
import { azimuth, destination, metres } from './map-geometry';
import { lonLatToMapCoordinate } from './map-utils';
import { AREA_OVERLAY_KEY } from './map-selection-layer';

export interface Construction {
    id: string;
    name: string;
    visible: boolean;
    spec: GeometrySpec;
}

/** Trois teintes sobres, distinctes, cyclées par ordre de création. */
const PALETTE = ['#0d9488', '#b45309', '#7c3aed'];

export function constructionColor(index: number): string {
    return PALETTE[index % PALETTE.length];
}

/** Largeur projetée d'un monde (EPSG:3857) — emprises et antiméridien. */
export const WORLD_WIDTH = 2 * Math.PI * 6378137;

/** Aligne les x projetés sur le monde du premier point (continuité ±180°). */
function unwrap(points: Coordinate[]): Coordinate[] {
    if (!points.length) {
        return points;
    }
    const x0 = points[0][0];
    return points.map(([x, y]) => [x - Math.round((x - x0) / WORLD_WIDTH) * WORLD_WIDTH, y]);
}

/** Sommets de l'arc de grand cercle a→b (pas ≤5 km, 128 max). */
function geodesic(a: Position, b: Position): Position[] {
    const length = metres(a, b);
    const bearing = azimuth(a, b);
    const steps = Math.min(128, Math.max(2, Math.ceil(length / 5000)));
    const out: Position[] = [];
    for (let i = 0; i <= steps; i++) {
        out.push(destination(a, length * (i / steps), bearing));
    }
    return out;
}

function toXY(p: Position): Coordinate {
    return lonLatToMapCoordinate(p.lon, p.lat);
}

function lineFeature(positions: Position[], color: string, opts: { dashed?: boolean } = {}): Feature<Geometry>[] {
    // Chemin éclaté en segments géodésiques, puis ramené sur un monde continu.
    const all: Position[] = [];
    for (let i = 1; i < positions.length; i++) {
        const seg = geodesic(positions[i - 1], positions[i]);
        all.push(...(all.length ? seg.slice(1) : seg));
    }
    if (all.length < 2) {
        return [];
    }
    const f = new Feature(new LineString(unwrap(all.map(toXY))));
    f.set(AREA_OVERLAY_KEY, true);
    f.setStyle([
        new Style({ stroke: new Stroke({ color: '#ffffff', width: 4, lineDash: opts.dashed ? [7, 7] : undefined }) }),
        new Style({ stroke: new Stroke({ color, width: 2, lineDash: opts.dashed ? [7, 7] : undefined }) })
    ]);
    return [f];
}

function polygonFeature(positions: Position[], color: string): Feature<Geometry>[] {
    // Anneau échantillonné sur la géodésique comme les lignes.
    const n = positions.length;
    const ringPositions: Position[] = [];
    positions.forEach((p, i) => {
        const seg = geodesic(p, positions[(i + 1) % n]);
        ringPositions.push(...seg.slice(0, -1));
    });
    const ring = unwrap(ringPositions.map(toXY));
    ring.push(ring[0]);
    const f = new Feature(new Polygon([ring]));
    f.set(AREA_OVERLAY_KEY, true);
    f.setStyle([
        new Style({
            stroke: new Stroke({ color: '#ffffff', width: 4 }),
            fill: new Fill({ color: `${color}22` })
        }),
        new Style({ stroke: new Stroke({ color, width: 2 }) })
    ]);
    return [f];
}

function circleFeature(center: Position, radiusM: number, color: string): Feature<Geometry> {
    const circle = circular([center.lon, center.lat], radiusM, 96)
        .transform('EPSG:4326', 'EPSG:3857') as Polygon;
    // Continuité locale près de la ligne de date.
    const ref = toXY(center);
    const ring = circle.getCoordinates()[0].map(([x, y]) =>
        [x - Math.round((x - ref[0]) / WORLD_WIDTH) * WORLD_WIDTH, y] as Coordinate);
    circle.setCoordinates([ring]);
    const f = new Feature(circle);
    f.set(AREA_OVERLAY_KEY, true);
    f.setStyle([
        new Style({
            stroke: new Stroke({ color: '#ffffff', width: 4 }),
            fill: new Fill({ color: `${color}1a` })
        }),
        new Style({ stroke: new Stroke({ color, width: 2 }) })
    ]);
    return f;
}

function anchorFeature(p: Position, color: string, label?: string): Feature<Geometry> {
    const f = new Feature(new Point(toXY(p)));
    f.set(AREA_OVERLAY_KEY, true);
    f.setStyle(new Style({
        image: new CircleStyle({
            radius: 4,
            fill: new Fill({ color }),
            stroke: new Stroke({ color: '#ffffff', width: 2 })
        }),
        text: label ? new Text({
            text: label,
            offsetY: -14,
            font: '600 11px sans-serif',
            fill: new Fill({ color }),
            stroke: new Stroke({ color: '#ffffff', width: 3 }),
            overflow: true
        }) : undefined
    }));
    return f;
}

function solutionFeature(p: Position, color: string, label: string): Feature<Geometry> {
    const f = new Feature(new Point(toXY(p)));
    f.set(AREA_OVERLAY_KEY, true);
    f.setStyle(new Style({
        image: new CircleStyle({
            radius: 8,
            fill: new Fill({ color }),
            stroke: new Stroke({ color: '#ffffff', width: 2 })
        }),
        text: new Text({
            text: label,
            offsetY: -16,
            font: '600 11px sans-serif',
            fill: new Fill({ color }),
            stroke: new Stroke({ color: '#ffffff', width: 3 }),
            overflow: true
        })
    }));
    return f;
}

/**
 * Features de la construction `index` (référence compacte `n` partagée avec la
 * liste). `result` est supposé déjà validé par `solveGeometry`.
 */
export function constructionFeatures(
    item: Construction,
    index: number,
    result: GeometryResult
): Feature<Geometry>[] {
    const { spec } = item;
    const color = constructionColor(index);
    const ref = `${index + 1}`;
    const out: Feature<Geometry>[] = [];
    const { points, distances, bearings } = spec;
    const sol = result.solutions[0];

    switch (spec.tool) {
        case 'distance':
        case 'bearing':
            out.push(...lineFeature(points, color));
            break;
        case 'midpoint':
            out.push(...lineFeature(points, color, { dashed: true }));
            break;
        case 'projection':
            if (sol) {
                out.push(...lineFeature([points[0], sol], color));
            }
            break;
        case 'area':
            out.push(...polygonFeature(points, color));
            break;
        case 'circle':
            out.push(circleFeature(points[0], distances[0], color));
            break;
        case 'circles':
            out.push(circleFeature(points[0], distances[0], color));
            out.push(circleFeature(points[1], distances[1], color));
            break;
        case 'trilateration':
            points.forEach((p, i) => out.push(circleFeature(p, distances[i], color)));
            break;
        case 'rays':
        case 'triangulation':
            // Une spec valide fournit toujours une solution : pas de cible
            // inventée — sans solution, on trace juste les ancres.
            if (sol) {
                points.forEach(p => {
                    out.push(...lineFeature([p, sol], color, { dashed: true }));
                });
            }
            break;
    }
    // Référence compacte sur l'ancre initiale quand l'outil n'a pas de
    // solution indépendante (distance, aire, cercle…).
    points.forEach((p, i) => {
        out.push(anchorFeature(p, color, !result.solutions.length && i === 0 ? ref : undefined));
    });
    result.solutions.forEach((p, i) => {
        out.push(solutionFeature(p, color, result.solutions.length > 1 ? `${ref}.${i + 1}` : ref));
    });
    return out;
}

/**
 * Features de tous les items visibles. `results[i]` est le résultat déjà
 * résolu pour `items[i]` (undefined si non résoluble — l'item est ignoré).
 */
export function renderWorkshop(
    source: VectorSource<Feature<Geometry>>,
    items: Construction[],
    results: (GeometryResult | undefined)[]
): void {
    source.clear();
    items.forEach((item, i) => {
        if (!item.visible || !results[i]) {
            return;
        }
        constructionFeatures(item, i, results[i]!).forEach(f => source.addFeature(f));
    });
}

/** Croquis des points validés pendant la collecte (statique). */
export function renderGeometryPick(
    source: VectorSource<Feature<Geometry>>,
    picked: Position[]
): void {
    // Le croquis vit sur la même couche, au-dessus des constructions.
    const color = '#0d9488';
    for (const f of source.getFeatures().filter(g => g.get('geoappPick'))) {
        source.removeFeature(f);
    }
    if (!picked.length) {
        return;
    }
    for (const p of picked) {
        const f = anchorFeature(p, color);
        f.set('geoappPick', true);
        source.addFeature(f);
    }
    if (picked.length >= 2) {
        for (const f of lineFeature(picked, color, { dashed: true })) {
            f.set('geoappPick', true);
            source.addFeature(f);
        }
    }
}

/**
 * Aperçu de survol pendant la collecte : un seul point + segment depuis le
 * dernier point, mis à jour à chaque pointermove (features dédiées, pas de
 * reconstruction du croquis entier).
 */
export function updatePickHover(
    source: VectorSource<Feature<Geometry>>,
    picked: Position[],
    hover?: Position
): void {
    for (const f of source.getFeatures().filter(g => g.get('geoappPickHover'))) {
        source.removeFeature(f);
    }
    if (!hover) {
        return;
    }
    const color = '#0d9488';
    const f = anchorFeature(hover, color);
    f.set('geoappPickHover', true);
    source.addFeature(f);
    const last = picked[picked.length - 1];
    if (last) {
        for (const lf of lineFeature([last, hover], color, { dashed: true })) {
            lf.set('geoappPickHover', true);
            source.addFeature(lf);
        }
    }
}

export type { GeometrySpec, GeometryResult };
