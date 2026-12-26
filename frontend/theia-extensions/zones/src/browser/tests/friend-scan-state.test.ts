/**
 * Tests du modèle « couverture d'analyse » d'un ami sur un périmètre.
 *
 * Ce qui est vérifié : une absence de trouvaille n'est une information
 * exploitable (« pas trouvée ») que sur une cache fraîchement vérifiée.
 * Jamais analysé, périmètre partiellement couvert, couverture expirée —
 * la matrice doit répondre « inconnu », pas affirmer un faux négatif.
 *
 * La couverture est **par cache** (`covered_codes`) : un scan de sortie
 * couvre son périmètre, et ce périmètre seul.
 */

import * as assert from 'assert/strict';
import {
    coverageLabel,
    coverageReliable,
    coveredSet,
    friendFindCell,
    scanCoverage,
} from '../friend-scan-state';
import type { FriendZoneScanEntry } from '../friends-types';

const scanned = (over: Partial<FriendZoneScanEntry> = {}): FriendZoneScanEntry => ({
    friend: 'Alan',
    scanned: true,
    is_stale: false,
    truncated: false,
    found_count: 2,
    zone_matches: 2,
    scanned_at: '2026-09-05T08:00:00+00:00',
    covered_codes: ['GC1', 'GC2'],
    ...over,
});

const SCOPE = ['GC1', 'GC2'];

// -------------------------------------------------- Couverture sur périmètre

{
    assert.equal(scanCoverage(undefined, SCOPE), 'unscanned', 'aucune entrée = jamais analysé');
    assert.equal(scanCoverage(scanned({ scanned: false }), SCOPE), 'unscanned');
    assert.equal(scanCoverage(scanned(), SCOPE), 'fresh', 'périmètre entièrement couvert');
    assert.equal(
        scanCoverage(scanned(), ['GC1']),
        'fresh',
        'un périmètre réduit entièrement couvert est à jour — c’est le scan de sortie'
    );
    assert.equal(
        scanCoverage(scanned(), ['GC1', 'GC2', 'GC3']),
        'partial',
        'une cache du périmètre non couverte = partiel'
    );
    assert.equal(
        scanCoverage(scanned({ covered_codes: [] }), SCOPE),
        'stale',
        'scan enregistré mais rien de couvert (expiré, tronqué, autre périmètre)'
    );
    assert.equal(
        scanCoverage(scanned({ covered_codes: undefined }), SCOPE),
        'stale',
        'une réponse ancienne sans covered_codes ne garantit rien'
    );
    assert.equal(
        scanCoverage(scanned(), []),
        'fresh',
        'périmètre vide : rien à vérifier'
    );
    // Le drapeau `truncated` n'inverse pas une couverture complète : un scan
    // tronqué n'écrit rien mais n'efface pas les vérifications antérieures.
    assert.equal(
        scanCoverage(scanned({ truncated: true }), SCOPE),
        'fresh',
        'la couverture prime sur le drapeau du dernier scan'
    );
}

// -------------------------------------------------- Ensemble couvert

{
    assert.deepEqual(coveredSet(scanned()), new Set(['GC1', 'GC2']));
    assert.deepEqual(coveredSet(undefined), new Set());
    assert.deepEqual(coveredSet(scanned({ covered_codes: undefined })), new Set());
}

// -------------------------------------------------- Fiabilité d'une absence

{
    assert.equal(coverageReliable('fresh'), true);
    assert.equal(coverageReliable('partial'), false);
    assert.equal(coverageReliable('stale'), false);
    assert.equal(coverageReliable('unscanned'), false);

    // Cellules de la matrice ami × cache : la couverture est par cache.
    assert.equal(friendFindCell(true, true), 'found', 'une trouvaille connue est trouvée');
    assert.equal(
        friendFindCell(true, false),
        'found',
        'une trouvaille connue reste trouvée même sans vérification (preuve du log)'
    );
    assert.equal(
        friendFindCell(false, true),
        'not_found',
        'cache vérifiée + aucune trouvaille = vrai négatif'
    );
    assert.equal(
        friendFindCell(false, false),
        'unknown',
        'cache non vérifiée : l’absence n’est pas une information'
    );
}

// -------------------------------------------------- Libellés

{
    assert.equal(coverageLabel('fresh'), 'à jour');
    assert.equal(coverageLabel('partial'), 'partielle');
    assert.equal(coverageLabel('stale'), 'obsolète');
    assert.equal(coverageLabel('unscanned'), 'non vérifié');
}

console.log('friend-scan-state: OK');
