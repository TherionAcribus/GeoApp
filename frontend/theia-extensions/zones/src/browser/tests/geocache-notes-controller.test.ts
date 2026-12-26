/**
 * Tests de la résolution de conflit avant envoi d'une note vers Geocaching.com.
 *
 * Ce qui est vérifié : l'envoi commence TOUJOURS par un import forcé (cache
 * 5 minutes contourné), même quand une note est déjà connue localement —
 * sinon « Ajouter » concaténerait à une version périmée et écraserait les
 * modifications faites sur GC.com entre-temps. Un échec d'import interrompt
 * l'envoi : mieux vaut ne rien envoyer qu'écraser à l'aveugle.
 */

import * as assert from 'assert/strict';
import { GeocacheNotesController, GeocacheNoteSyncConflictDecision } from '../geocache-notes-controller';
import { GeocacheNoteDto } from '../geocache-notes-types';

function makeNote(content: string): GeocacheNoteDto {
    return {
        id: 7,
        content,
        note_type: 'user',
        source: 'user',
        created_at: null,
        updated_at: null,
    };
}

interface FakeServiceState {
    gcNote: string | null;
    syncFromCalls: Array<{ geocacheId: number; force: boolean }>;
    syncToCalls: Array<{ noteId: number; geocacheId: number; content: string }>;
    failSyncFrom?: boolean;
}

function makeController(state: FakeServiceState): GeocacheNotesController {
    const fakeService = {
        syncFromGeocaching: async (geocacheId: number, force = false) => {
            state.syncFromCalls.push({ geocacheId, force });
            if (state.failSyncFrom) {
                throw new Error('502 Impossible de récupérer la note sur Geocaching.com');
            }
            return {
                geocache_id: geocacheId,
                gc_code: 'GCX',
                gc_personal_note: state.gcNote,
                gc_personal_note_synced_at: null,
            };
        },
        syncToGeocaching: async (noteId: number, geocacheId: number, content: string) => {
            state.syncToCalls.push({ noteId, geocacheId, content });
            return {
                geocache_id: geocacheId,
                gc_code: 'GCX',
                gc_personal_note: content,
                gc_personal_note_last_pushed_at: null,
            };
        },
    } as any;
    const fakePreferences = { getGcPersonalNoteAutoSyncMode: () => 'manual' } as any;
    return new GeocacheNotesController(fakeService, fakePreferences);
}

const noConflict = async (): Promise<GeocacheNoteSyncConflictDecision> => 'replace';

async function testFreshImportEvenWhenLocalCacheExists(): Promise<void> {
    const state: FakeServiceState = {
        // La note a changé sur GC.com depuis l'import local : la version
        // locale « vieille version » est périmée.
        gcNote: 'version FRAICHE modifiée sur le terrain',
        syncFromCalls: [],
        syncToCalls: [],
    };
    const controller = makeController(state);

    const decisions: Array<{ existing: string }> = [];
    await controller.syncUserNoteToGeocaching(
        { geocacheId: 42, note: makeNote('ma note'), },
        async existing => { decisions.push({ existing }); return 'append'; }
    );

    assert.equal(state.syncFromCalls.length, 1, 'un import a lieu même si le cache local est rempli');
    assert.equal(state.syncFromCalls[0].force, true, 'l\'import contourne le cache 5 minutes');
    assert.equal(decisions[0]?.existing, 'version FRAICHE modifiée sur le terrain',
        'le conflit est détecté sur la version fraîche, pas la version périmée');
    assert.equal(
        state.syncToCalls[0]?.content,
        'version FRAICHE modifiée sur le terrain\n\nma note',
        '« Ajouter » concatène à la version réelle de GC.com'
    );
}

async function testImportFailureAbortsPush(): Promise<void> {
    const state: FakeServiceState = {
        gcNote: null,
        syncFromCalls: [],
        syncToCalls: [],
        failSyncFrom: true,
    };
    const controller = makeController(state);

    await assert.rejects(
        () => controller.syncUserNoteToGeocaching(
            { geocacheId: 42, note: makeNote('ma note'), },
            noConflict
        ),
        /502/,
        'l\'échec d\'import se propage'
    );
    assert.equal(state.syncToCalls.length, 0, 'aucun envoi aveugle après un import raté');
}

async function testNoConflictWhenGcNoteEmpty(): Promise<void> {
    const state: FakeServiceState = { gcNote: null, syncFromCalls: [], syncToCalls: [] };
    const controller = makeController(state);

    let conflictAsked = false;
    await controller.syncUserNoteToGeocaching(
        { geocacheId: 42, note: makeNote('ma note'), },
        async () => { conflictAsked = true; return 'replace'; }
    );

    assert.equal(conflictAsked, false, 'pas de dialogue si GC.com n\'a pas de note');
    assert.equal(state.syncToCalls[0]?.content, 'ma note');
}

async function testNoteDeletedOnGcComNoLongerConflicts(): Promise<void> {
    // Le cache local croit qu'il y a une note, mais elle a été vidée sur
    // GC.com : aucun conflit ne doit être demandé.
    const state: FakeServiceState = { gcNote: '', syncFromCalls: [], syncToCalls: [] };
    const controller = makeController(state);

    let conflictAsked = false;
    await controller.syncUserNoteToGeocaching(
        { geocacheId: 42, note: makeNote('ma note'), },
        async () => { conflictAsked = true; return 'append'; }
    );

    assert.equal(conflictAsked, false);
    assert.equal(state.syncToCalls[0]?.content, 'ma note');
}

async function testNonUserNoteNeverPushed(): Promise<void> {
    const state: FakeServiceState = { gcNote: 'x', syncFromCalls: [], syncToCalls: [] };
    const controller = makeController(state);
    const systemNote = { ...makeNote('auto'), source: 'earthcoach' };

    const result = await controller.syncUserNoteToGeocaching(
        { geocacheId: 42, note: systemNote, },
        noConflict
    );

    assert.equal(result.cancelled, true);
    assert.equal(state.syncFromCalls.length, 0, 'même pas d\'import pour une note non-user');
}

async function testMarkdownFlattenedBeforePush(): Promise<void> {
    const state: FakeServiceState = { gcNote: '', syncFromCalls: [], syncToCalls: [] };
    const controller = makeController(state);

    await controller.syncUserNoteToGeocaching(
        { geocacheId: 42, note: makeNote('**N 48° 51.ABC**\nvoir [le checker](https://example.com/c)\n- étape 1\n- étape 2'), },
        noConflict
    );

    assert.equal(
        state.syncToCalls[0]?.content,
        'N 48° 51.ABC\nvoir le checker (https://example.com/c)\n\n- étape 1\n- étape 2',
        'le Markdown est aplati en texte brut : emphases sans marqueurs, lien déplié, puces conservées'
    );
}

async function testAppendKeepsExistingGcNoteVerbatim(): Promise<void> {
    // La note existante sur GC.com peut contenir des asterisques littéraux
    // (multiplications, coordonnées) : la conversion ne doit JAMAIS la retoucher,
    // seul le nouveau texte est aplati.
    const state: FakeServiceState = { gcNote: 'A = 3 *x* 5 et **tel quel**', syncFromCalls: [], syncToCalls: [] };
    const controller = makeController(state);

    await controller.syncUserNoteToGeocaching(
        { geocacheId: 42, note: makeNote('**gras** nouveau'), },
        async () => 'append'
    );

    assert.equal(
        state.syncToCalls[0]?.content,
        'A = 3 *x* 5 et **tel quel**\n\ngras nouveau',
        'la note GC.com existante est concaténée verbatim, seul le nouveau texte est aplati'
    );
}

async function main(): Promise<void> {
    await testFreshImportEvenWhenLocalCacheExists();
    await testImportFailureAbortsPush();
    await testNoConflictWhenGcNoteEmpty();
    await testNoteDeletedOnGcComNoLongerConflicts();
    await testNonUserNoteNeverPushed();
    await testMarkdownFlattenedBeforePush();
    await testAppendKeepsExistingGcNoteVerbatim();
    console.log('geocache-notes-controller: OK');
}

main().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
