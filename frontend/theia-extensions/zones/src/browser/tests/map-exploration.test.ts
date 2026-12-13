/**
 * Exploration de la carte : filtre texte/type/état, pastilles d'état ordonnées
 * et distance de regroupement adaptée au zoom. Cas couverts : accents pliés,
 * `found` inconnu jamais assimilé à « non trouvée », priorité des pastilles,
 * indépendance corrigée/résolue, statuts normalisés, bornes exactes du zoom.
 */
import * as assert from 'assert/strict';
import {
    EMPTY_MAP_FILTER,
    clusterDistanceForZoom,
    isEmptyMapFilter,
    mapBadges,
    matchesMapFilter,
    MapFilter
} from '../map/map-exploration';
import type { MapGeocache } from '../map/map-layer-manager';

function gc(partial: Partial<MapGeocache>): MapGeocache {
    return {
        id: 1,
        gc_code: 'GC12345',
        name: 'Une cache',
        cache_type: 'Traditional Cache',
        latitude: 48.5,
        longitude: 2.35,
        ...partial
    };
}

function filter(partial: Partial<MapFilter>): MapFilter {
    return { ...EMPTY_MAP_FILTER, ...partial };
}

function testQueryFold(): void {
    const target = gc({ gc_code: 'GCAB12', name: 'Forêt de Chênes' });
    assert.equal(matchesMapFilter(target, filter({ query: 'foret' })), true, 'accent plié dans le nom');
    assert.equal(matchesMapFilter(target, filter({ query: ' CHÊNES ' })), true, 'majuscules + espaces');
    assert.equal(matchesMapFilter(target, filter({ query: 'gcab' })), true, 'code en minuscules');
    assert.equal(matchesMapFilter(target, filter({ query: 'introuvable' })), false, 'ni code ni nom');
}

function testTypeExact(): void {
    const target = gc({ cache_type: 'Multi-cache' });
    assert.equal(matchesMapFilter(target, filter({ type: 'Multi-cache' })), true);
    assert.equal(matchesMapFilter(target, filter({ type: 'multi' })), false, 'le type reste une égalité exacte');
    assert.equal(matchesMapFilter(target, filter({ type: 'Traditional Cache' })), false);
}

function testUnknownFoundIsNotUnfound(): void {
    const unknown = gc({ found: undefined });
    assert.equal(matchesMapFilter(unknown, filter({ state: 'unfound' })), false, 'found inconnu ≠ non trouvée');
    assert.equal(matchesMapFilter(unknown, filter({ state: 'found' })), false);
    assert.equal(matchesMapFilter(gc({ found: false }), filter({ state: 'unfound' })), true);
    assert.equal(matchesMapFilter(gc({ found: true }), filter({ state: 'found' })), true);
    assert.equal(matchesMapFilter(gc({ found: false }), filter({ state: 'found' })), false);
}

function testSolvedStates(): void {
    assert.equal(matchesMapFilter(gc({ solved: 'solved' }), filter({ state: 'solved' })), true);
    assert.equal(matchesMapFilter(gc({ solved: 'in_progress' }), filter({ state: 'solved' })), false);
    assert.equal(matchesMapFilter(gc({ solved: 'in_progress' }), filter({ state: 'progress' })), true);
    assert.equal(matchesMapFilter(gc({ solved: 'not_solved' }), filter({ state: 'progress' })), false);
    assert.equal(matchesMapFilter(gc({ solved: undefined }), filter({ state: 'solved' })), false);
}

function testCorrectedIndependentFromSolved(): void {
    const correctedOnly = gc({ is_corrected: true, solved: 'not_solved' });
    const solvedOnly = gc({ is_corrected: false, solved: 'solved' });
    assert.equal(matchesMapFilter(correctedOnly, filter({ state: 'corrected' })), true);
    assert.equal(matchesMapFilter(correctedOnly, filter({ state: 'solved' })), false, 'corrigée non résolue ≠ résolue');
    assert.equal(matchesMapFilter(solvedOnly, filter({ state: 'corrected' })), false, 'résolue non corrigée ≠ corrigée');
    assert.equal(matchesMapFilter(solvedOnly, filter({ state: 'solved' })), true);
}

function testStatuses(): void {
    assert.equal(matchesMapFilter(gc({ status: 'disabled' }), filter({ state: 'disabled' })), true);
    assert.equal(matchesMapFilter(gc({ status: 'Temporarily_Disabled' }), filter({ state: 'disabled' })), true, 'normalisé');
    assert.equal(matchesMapFilter(gc({ status: 'archived' }), filter({ state: 'disabled' })), false);
    assert.equal(matchesMapFilter(gc({ status: 'Archived' }), filter({ state: 'archived' })), true);
    assert.equal(matchesMapFilter(gc({ status: undefined }), filter({ state: 'archived' })), false);
    assert.equal(matchesMapFilter(gc({ status: ' active ' }), filter({ state: 'disabled' })), false);
}

function testCombinations(): void {
    const target = gc({ cache_type: 'Mystery Cache', found: false, name: 'La forêt bleue' });
    assert.equal(matchesMapFilter(target, filter({ query: 'forêt', type: 'Mystery Cache', state: 'unfound' })), true, 'ET des trois');
    assert.equal(matchesMapFilter(target, filter({ query: 'forêt', state: 'found' })), false, 'un critère échouant suffit');
    assert.equal(isEmptyMapFilter(EMPTY_MAP_FILTER), true);
    assert.equal(isEmptyMapFilter(filter({ query: '  ' })), true, 'espaces seuls = vide');
    assert.equal(isEmptyMapFilter(filter({ state: 'found' })), false);
}

function testBadgePriority(): void {
    // Archivée d'abord (statut bloquant), puis désactivée ; archivée exclut désactivée.
    assert.equal(mapBadges({ status: 'archived', found: true })[0].symbol, '×');
    assert.equal(mapBadges({ status: 'disabled' })[0].symbol, '!');
    assert.equal(mapBadges({ status: 'temporarily_disabled' })[0].label, 'Désactivée');
    // Trouvée avant corrigée, corrigée avant résolue.
    const order = mapBadges({ found: true, is_corrected: true, solved: 'solved' }).map(b => b.symbol);
    assert.deepEqual(order, ['✓', '◎', 'S']);
    // Résolue ≠ corrigée : 'S' et '◎' ne fusionnent jamais.
    assert.deepEqual(mapBadges({ solved: 'solved' }).map(b => b.symbol), ['S']);
    assert.deepEqual(mapBadges({ is_corrected: true }).map(b => b.symbol), ['◎']);
    assert.equal(mapBadges({ solved: 'in_progress' })[0].symbol, '…');
    assert.equal(mapBadges({}).length, 0, 'aucun état → rien');
}

function testClusterDistanceBoundaries(): void {
    assert.equal(clusterDistanceForZoom(1), 52);
    assert.equal(clusterDistanceForZoom(9.99), 52);
    assert.equal(clusterDistanceForZoom(10), 40, 'borne 10 incluse dans le palier suivant');
    assert.equal(clusterDistanceForZoom(13.99), 40);
    assert.equal(clusterDistanceForZoom(14), 28);
    assert.equal(clusterDistanceForZoom(16.99), 28);
    assert.equal(clusterDistanceForZoom(17), 20);
    assert.equal(clusterDistanceForZoom(25), 20);
}

testQueryFold();
testTypeExact();
testUnknownFoundIsNotUnfound();
testSolvedStates();
testCorrectedIndependentFromSolved();
testStatuses();
testCombinations();
testBadgePriority();
testClusterDistanceBoundaries();

console.log('map-exploration tests: all passed');
