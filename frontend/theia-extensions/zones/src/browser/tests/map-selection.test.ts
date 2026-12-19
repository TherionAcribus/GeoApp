/**
 * Sélection géographique : rectangle (bords/coins inclus, coins inversés),
 * polygone concave (dedans/encoche/arête diagonale), rayon en mètres réels,
 * formes dégénérées, ligne de date et position courante des caches.
 */
import * as assert from 'assert/strict';
import { buildSelection, selectInArea } from '../map/map-selection';
import { lonLatToMapCoordinate, mapCoordinateToLonLat } from '../map/map-utils';
import type { MapGeocache } from '../map/map-layer-manager';

function gc(latitude: number, longitude: number, extra: Partial<MapGeocache> = {}): MapGeocache {
    return {
        id: 1,
        gc_code: 'GC-T',
        name: 't',
        latitude,
        longitude,
        found: false,
        ...extra
    } as MapGeocache;
}

function testRectangleInclusiveAndReversed(): void {
    const a = lonLatToMapCoordinate(2.0, 48.0);
    const b = lonLatToMapCoordinate(2.2, 48.2);
    // Coins donnés à l'envers : le rectangle est le même.
    const area = buildSelection('rectangle', [b, a], 500);
    assert.ok(area, 'rectangle construit');
    const inside = selectInArea(area!, [
        gc(48.1, 2.1),        // centre : dedans
        gc(48.0, 2.1),        // bord sud : inclus
        gc(48.0, 2.0),        // coin sud-ouest : inclus
        gc(48.3, 2.1),        // dehors
        gc(48.1, 1.9)         // dehors
    ]);
    assert.equal(inside.length, 3, `attendu 3, obtenu ${inside.length}`);
}

function testConcavePolygon(): void {
    // Carré [0,2]×[0,2] avec une encoche : le coin supérieur droit manque.
    const ring = [[0, 0], [2, 0], [2, 1], [1, 1], [1, 2], [0, 2]]
        .map(([lon, lat]) => lonLatToMapCoordinate(lon, lat));
    const area = buildSelection('polygon', ring, 500)!;
    assert.ok(area, 'polygone construit');
    const res = selectInArea(area, [
        gc(0.5, 0.5),   // dedans
        gc(1.5, 1.5),   // dans l'encoche : dehors
        gc(0.0, 1.0)    // arête ouest : inclus
    ]);
    assert.equal(res.length, 2, `attendu 2, obtenu ${res.length}`);
    // Point exactement sur l'arête diagonale projetée (le milieu projeté de
    // l'arête [2,0]→[0,2] n'est pas (1,1) en lon/lat, Mercator n'est pas
    // linéaire) — il doit compter comme dedans, un point clairement au nord
    // de l'arête comme dehors.
    const tri = [[0, 0], [2, 0], [0, 2]].map(([lon, lat]) => lonLatToMapCoordinate(lon, lat));
    const triArea = buildSelection('polygon', tri, 500)!;
    const [edgeLon, edgeLat] = mapCoordinateToLonLat([(tri[1][0] + tri[2][0]) / 2, (tri[1][1] + tri[2][1]) / 2]);
    const onEdge = selectInArea(triArea, [gc(edgeLat, edgeLon)]);
    assert.equal(onEdge.length, 1, 'arête diagonale inclusive');
    const outside = selectInArea(triArea, [gc(edgeLat + 0.01, edgeLon)]);
    assert.equal(outside.length, 0, 'juste au nord de l\'arête : dehors');
}

function testDegenerateAndInvalid(): void {
    assert.equal(buildSelection('rectangle', [], 500), undefined);
    assert.equal(buildSelection('rectangle', [lonLatToMapCoordinate(1, 1)], 500), undefined);
    assert.equal(buildSelection('polygon', [lonLatToMapCoordinate(0, 0), lonLatToMapCoordinate(1, 1)], 500), undefined);
    // Trois sommets colinéaires (en projeté) : aire nulle → undefined (le
    // dessin peut réessayer).
    assert.equal(buildSelection('polygon', [[0, 0], [1000, 1000], [2000, 2000]], 500), undefined);
    // Points NaN refusés.
    assert.equal(buildSelection('rectangle', [[NaN, 0], lonLatToMapCoordinate(1, 1)], 500), undefined);
    // Rayon : hors bornes et NaN refusés.
    const c = lonLatToMapCoordinate(2, 48);
    assert.equal(buildSelection('radius', [c], 0), undefined);
    assert.equal(buildSelection('radius', [c], NaN), undefined);
    assert.equal(buildSelection('radius', [c], 100001), undefined);
    assert.ok(buildSelection('radius', [c], 100000), 'borne haute acceptée');
}

function testRadiusRealMetres(): void {
    // À 60° de latitude les mètres Mercator doublent : on mesure en mètres
    // réels. 0.015° de longitude à 60° ≈ 835 m (dedans pour 1000 m),
    // 0.020° ≈ 1113 m (dehors).
    const center = lonLatToMapCoordinate(10, 60);
    const area = buildSelection('radius', [center], 1000)!;
    assert.equal(area.tool, 'radius');
    assert.ok(area.center && area.outline.getArea() > 0);
    const res = selectInArea(area, [gc(60, 10.015), gc(60, 10.020), gc(60.005, 10)]);
    assert.equal(res.length, 2, `attendu 2, obtenu ${res.length}`);
}

function testUsesCurrentPosition(): void {
    // selectInArea lit latitude/longitude (position courante : corrigée si le
    // mappeur l'a fournie, publiée sinon) — jamais une paire « originale ».
    const area = buildSelection('rectangle',
        [lonLatToMapCoordinate(2.0, 48.0), lonLatToMapCoordinate(2.2, 48.2)], 500)!;
    const res = selectInArea(area, [
        gc(48.1, 2.1, { original_latitude: 0, original_longitude: 0 } as Partial<MapGeocache>),
        gc(0, 0) // position « publiée » fictive hors zone
    ]);
    assert.equal(res.length, 1);
    // Coordonnées invalides ignorées.
    assert.equal(selectInArea(area, [gc(NaN, 2.1), gc(91, 2.1)]).length, 0);
}

function testDatelineWrap(): void {
    // Rectangle tracé à travers ±180° : points projetés à +179.9° et -179.9°
    // forment une bande fine autour de la ligne de date, pas toute la mappemonde.
    const area = buildSelection('rectangle',
        [lonLatToMapCoordinate(179.9, 10), lonLatToMapCoordinate(-179.9, 10.2)], 500)!;
    const res = selectInArea(area, [
        gc(10.1, 180),    // sur la ligne : dedans (l'équivalent -180 est normalisé)
        gc(10.1, -179.95),// dedans
        gc(10.1, 179.95), // dedans
        gc(10.1, 170),    // dehors
        gc(10.4, 180)     // au nord : dehors
    ]);
    assert.equal(res.length, 3, `attendu 3, obtenu ${res.length}`);
}

function testFilteredRowsChange(): void {
    const area = buildSelection('rectangle',
        [lonLatToMapCoordinate(2.0, 48.0), lonLatToMapCoordinate(2.2, 48.2)], 500)!;
    const rows = [gc(48.1, 2.1), gc(48.15, 2.15), gc(50, 5)];
    assert.equal(selectInArea(area, rows).length, 2);
    // Le même périmètre appliqué à des lignes déjà filtrées recalcule sans recadrer.
    assert.equal(selectInArea(area, rows.slice(1)).length, 1);
    assert.equal(selectInArea(area, []).length, 0);
}

testRectangleInclusiveAndReversed();
testConcavePolygon();
testDegenerateAndInvalid();
testRadiusRealMetres();
testUsesCurrentPosition();
testDatelineWrap();
testFilteredRowsChange();

console.log('map-selection tests: all passed');
