/**
 * Couche de croquis/résultat de la sélection géographique : styles et rendu
 * des features (toutes taguées `geoappAreaOverlay` pour que les gestionnaires
 * de hit-test de la carte les ignorent). zIndex 9 : sous les marqueurs.
 */
import Feature from 'ol/Feature';
import { Coordinate } from 'ol/coordinate';
import { LineString, MultiPoint, Point, Polygon } from 'ol/geom';
import { fromExtent } from 'ol/geom/Polygon';
import { boundingExtent } from 'ol/extent';
import { Fill, Stroke, Style, Circle as CircleStyle } from 'ol/style';
import VectorSource from 'ol/source/Vector';
import type { Geometry } from 'ol/geom';
import type { MapGeocache } from './map-layer-manager';
import { lonLatToMapCoordinate } from './map-utils';
import type { AreaSelection, SelectionTool } from './map-selection';
import { buildSelection } from './map-selection';

export const AREA_OVERLAY_KEY = 'geoappAreaOverlay';

export type SketchFeature = Feature<Geometry>;

const OUTLINE_CASING = new Style({
    stroke: new Stroke({ color: '#ffffff', width: 4 }),
    fill: new Fill({ color: 'rgba(7, 94, 89, 0.12)' })
});
const OUTLINE_STROKE = new Style({
    stroke: new Stroke({ color: '#075e59', width: 2 })
});
const SKETCH_LINE = new Style({
    stroke: new Stroke({ color: '#075e59', width: 2, lineDash: [6, 6] })
});
const SKETCH_LINE_CASING = new Style({
    stroke: new Stroke({ color: '#ffffff', width: 4, lineDash: [6, 6] })
});
const VERTEX_STYLE = new Style({
    image: new CircleStyle({
        radius: 4,
        fill: new Fill({ color: '#075e59' }),
        stroke: new Stroke({ color: '#ffffff', width: 2 })
    })
});
const MATCH_RING_CASING = new Style({
    image: new CircleStyle({
        radius: 19,
        stroke: new Stroke({ color: '#ffffff', width: 3 })
    })
});
const MATCH_RING = new Style({
    image: new CircleStyle({
        radius: 17,
        stroke: new Stroke({ color: '#0d9488', width: 3 })
    })
});

/** Style de feature de croquis : anneaux pour les correspondances, etc. */
export function sketchStyles(feature: Feature<Geometry>): Style | Style[] {
    const geom = feature.getGeometry();
    if (geom instanceof MultiPoint) {
        return [MATCH_RING_CASING, MATCH_RING];
    }
    if (geom instanceof Point) {
        return VERTEX_STYLE;
    }
    if (geom instanceof LineString) {
        return [SKETCH_LINE_CASING, SKETCH_LINE];
    }
    return [OUTLINE_CASING, OUTLINE_STROKE];
}

function tagged(geom: Geometry): SketchFeature {
    const f = new Feature(geom);
    f.set(AREA_OVERLAY_KEY, true);
    return f;
}

export interface DrawingState {
    tool: SelectionTool;
    points: Coordinate[];
    /** Rayon figé au lancement du brouillon (mètres). */
    radius: number;
}

/**
 * Dessine le brouillon en cours : sommets marqués, arêtes réelles entre les
 * points validés, aperçu jusqu'au point `hover` (cercle de rayon réel pour
 * l'outil rayon, rectangle jusqu'au coin opposé, ruban de polygone).
 */
export function redrawSketch(
    source: VectorSource<SketchFeature>,
    state: DrawingState,
    hover?: Coordinate
): void {
    source.clear();
    for (const p of state.points) {
        source.addFeature(tagged(new Point(p)));
    }
    if (state.tool === 'radius') {
        // Centre validé ou aperçu sous le curseur.
        const center = state.points[0] ?? hover;
        if (center) {
            if (!state.points.length) {
                source.addFeature(tagged(new Point(center)));
            }
            const preview = buildSelection('radius', [center], state.radius);
            if (preview) {
                source.addFeature(tagged(preview.outline));
            }
        }
        return;
    }
    const committed = state.points;
    if (state.tool === 'rectangle') {
        if (committed.length === 1 && hover) {
            source.addFeature(tagged(fromExtent(boundingExtent([committed[0], hover]))));
        }
        return;
    }
    // Polygone : arêtes entre sommets validés, prolongées jusqu'au survol.
    if (committed.length >= 2) {
        source.addFeature(tagged(new LineString(
            committed.length >= 3 ? [...committed, committed[0]] : committed)));
    }
    if (committed.length >= 1 && hover) {
        source.addFeature(tagged(new LineString([committed[committed.length - 1], hover])));
        if (committed.length >= 2) {
            source.addFeature(tagged(new LineString([hover, committed[0]])));
        }
    }
}

/**
 * Dessine l'aire terminée : contour rempli et anneaux ouverts sur les
 * géocaches correspondantes (aucun anneau si le résultat est vide).
 */
export function renderCompleted(
    source: VectorSource<SketchFeature>,
    selection: AreaSelection,
    matches: MapGeocache[]
): void {
    source.clear();
    source.addFeature(tagged(selection.outline));
    const hits = matches.filter(gc => Number.isFinite(gc.latitude) && Number.isFinite(gc.longitude));
    if (hits.length) {
        source.addFeature(tagged(new MultiPoint(
            hits.map(gc => lonLatToMapCoordinate(gc.longitude!, gc.latitude!)))));
    }
}
