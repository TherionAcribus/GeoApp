/**
 * Builders du menu contextuel de la carte.
 *
 * Ce qui se teste ici est la logique de composition des menus : quelles entrées
 * apparaissent selon les callbacks disponibles et l'état de la sélection. Ces
 * règles étaient noyées dans le gestionnaire de clic ; une régression y rendait
 * des actions impossibles sans aucun message d'erreur.
 */
import * as assert from 'assert/strict';
import {
    MapMenuDeps,
    MenuFeatureProperties,
    buildWaypointMenuItems,
    buildDetectedCoordinateMenuItems,
    buildGeocacheMenuItems,
    buildCoordinatesMenuItems,
    countLinkedPoints,
    requestListSelection
} from '../map/map-context-menu-builders';
import { MapGeocache } from '../map/map-layer-manager';

function makeDeps(overrides: Partial<MapMenuDeps> = {}): MapMenuDeps {
    return {
        callbacks: {
            openGeocacheDetails: () => undefined
        },
        selectedGeocacheIds: new Set<number>(),
        geocaches: [],
        groupHighlights: new Map<number, string>(),
        setGroupHighlights: () => undefined,
        ...overrides
    };
}

function labels(items: { label?: string; separator?: boolean }[]): string[] {
    return items.filter(i => !i.separator).map(i => i.label ?? '');
}

function testWaypointMenuRequiresCallbacks(): void {
    const props = { isWaypoint: true, waypointId: 7, name: 'WP1' } as unknown as MenuFeatureProperties;
    // Sans callbacks : ni correction ni suppression ne sont proposées.
    const bare = labels(buildWaypointMenuItems(props, makeDeps()));
    assert.ok(!bare.some(l => l.includes('coordonnées corrigées')), bare.join('|'));
    assert.ok(!bare.some(l => l.includes('Supprimer')), bare.join('|'));

    // Avec callbacks : les deux apparaissent.
    const full = labels(buildWaypointMenuItems(props, makeDeps({
        callbacks: {
            openGeocacheDetails: () => undefined,
            onDeleteWaypoint: () => undefined,
            onSetWaypointAsCorrectedCoords: () => undefined
        }
    })));
    assert.ok(full.some(l => l.includes('coordonnées corrigées')), full.join('|'));
    assert.ok(full.some(l => l.includes('Supprimer le waypoint')), full.join('|'));
}

function testDetectedMenuFormatsCoordinates(): void {
    const props = {
        isDetectedCoordinate: true,
        latDecimal: 48.8566,
        lonDecimal: 2.3522
    } as unknown as MenuFeatureProperties;
    const bare = labels(buildDetectedCoordinateMenuItems(props, makeDeps()));
    // Format GC exact et format décimal copiables.
    assert.ok(bare.some(l => l.includes('N 48° 51.396 E 002° 21.132')), bare.join('|'));
    assert.ok(bare.some(l => l.includes('48.856600, 2.352200')), bare.join('|'));
}

function testDetectedMenuBruteForceDeletion(): void {
    const base = { isDetectedCoordinate: true, latDecimal: 1, lonDecimal: 2 } as unknown as MenuFeatureProperties;
    // Sans bruteForceId : pas d'entrée de suppression.
    assert.ok(!labels(buildDetectedCoordinateMenuItems(base, makeDeps())).some(l => l.includes('Supprimer ce point')));
    // Avec : l'entrée apparaît.
    const withBf = { ...base, bruteForceId: 'bf-1' };
    assert.ok(labels(buildDetectedCoordinateMenuItems(withBf, makeDeps())).some(l => l.includes('Supprimer ce point')));
}

function testGeocacheMenuSelectionLabels(): void {
    const props = { id: 42, gc_code: 'GC123', name: 'Test' } as unknown as MenuFeatureProperties;
    const deps = makeDeps({ onChangeListSelection: () => undefined });
    // Non sélectionnée : proposer la sélection.
    assert.ok(labels(buildGeocacheMenuItems(props, deps)).some(l => l === 'Sélectionner dans la liste'));
    // Déjà sélectionnée : proposer le retrait.
    const depsSel = makeDeps({ onChangeListSelection: () => undefined, selectedGeocacheIds: new Set([42]) });
    const itemsSel = labels(buildGeocacheMenuItems(props, depsSel));
    assert.ok(itemsSel.some(l => l === 'Retirer de la sélection'), itemsSel.join('|'));
    // Et comme la sélection n'est pas vide, « Vider la sélection (1) » est proposé.
    assert.ok(itemsSel.some(l => l.includes('Vider la sélection (1)')), itemsSel.join('|'));
}

function testGeocacheMenuGroupHighlightGating(): void {
    const props = { id: 42, gc_code: 'GC123' } as unknown as MenuFeatureProperties;
    // Cache sans waypoint : pas d'option de cercle.
    const noWp = makeDeps({ geocaches: [{ id: 42, gc_code: 'GC123', waypoints: [] } as unknown as MapGeocache] });
    assert.ok(!labels(buildGeocacheMenuItems(props, noWp)).some(l => l.includes('Entourer')));
    // Cache avec un waypoint géolocalisé : l'option apparaît.
    const withWp = makeDeps({
        geocaches: [{ id: 42, gc_code: 'GC123', waypoints: [{ latitude: 48, longitude: 2 }] } as unknown as MapGeocache]
    });
    assert.ok(labels(buildGeocacheMenuItems(props, withWp)).some(l => l.includes('Entourer la cache et ses waypoints')));
}

function testCountLinkedPoints(): void {
    assert.equal(countLinkedPoints(undefined), 0);
    assert.equal(countLinkedPoints({ waypoints: [] } as unknown as MapGeocache), 0);
    // Les waypoints sans coordonnées ne comptent pas.
    assert.equal(countLinkedPoints({ waypoints: [{ latitude: null, longitude: null }] } as unknown as MapGeocache), 0);
    assert.equal(countLinkedPoints({ waypoints: [{ latitude: 48, longitude: 2 }] } as unknown as MapGeocache), 1);
    // Cache corrigée : les coordonnées d'origine comptent comme point lié.
    assert.equal(countLinkedPoints({
        waypoints: [],
        is_corrected: true,
        original_latitude: 48,
        original_longitude: 2
    } as unknown as MapGeocache), 1);
}

function testCoordinatesMenuGroupSelection(): void {
    const deps = makeDeps({ onChangeListSelection: () => undefined });
    // Un seul id ou aucun : pas d'entrée de groupe.
    assert.ok(!labels(buildCoordinatesMenuItems(2, 48, [1], deps)).some(l => l.includes('caches du groupe')));
    // Plusieurs : la sélection groupée est proposée.
    const group = labels(buildCoordinatesMenuItems(2, 48, [1, 2, 3], deps));
    assert.ok(group.some(l => l === 'Sélectionner les 3 caches du groupe'), group.join('|'));
    // Toutes déjà cochées : proposer le retrait.
    const depsAll = makeDeps({ onChangeListSelection: () => undefined, selectedGeocacheIds: new Set([1, 2, 3]) });
    assert.ok(labels(buildCoordinatesMenuItems(2, 48, [1, 2, 3], depsAll)).some(l => l === 'Retirer les 3 caches du groupe'));
}

function testRequestListSelectionModes(): void {
    const calls: Array<[number[], string]> = [];
    const onChange = (ids: number[], mode: 'toggle' | 'add' | 'remove' | 'clear') => { calls.push([ids, mode]); };

    // Cache unique : toggle.
    requestListSelection([5], new Set(), onChange);
    assert.deepEqual(calls.pop(), [[5], 'toggle']);

    // Groupe partiellement coché : on ajoute tout (imprévisible sinon).
    requestListSelection([1, 2, 3], new Set([1]), onChange);
    assert.deepEqual(calls.pop(), [[1, 2, 3], 'add']);

    // Groupe entièrement coché : on retire tout.
    requestListSelection([1, 2, 3], new Set([1, 2, 3]), onChange);
    assert.deepEqual(calls.pop(), [[1, 2, 3], 'remove']);

    // Sans callback ou sans id : rien ne part.
    requestListSelection([], new Set(), onChange);
    requestListSelection([1], new Set(), undefined);
    assert.equal(calls.length, 0);
}

testWaypointMenuRequiresCallbacks();
testDetectedMenuFormatsCoordinates();
testDetectedMenuBruteForceDeletion();
testGeocacheMenuSelectionLabels();
testGeocacheMenuGroupHighlightGating();
testCountLinkedPoints();
testCoordinatesMenuGroupSelection();
testRequestListSelectionModes();

console.log('map-context-menu-builders.test.ts OK');
