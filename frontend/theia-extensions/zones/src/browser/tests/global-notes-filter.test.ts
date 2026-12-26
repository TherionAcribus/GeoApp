import * as assert from 'assert/strict';
import { DEFAULT_GLOBAL_FILTER, filterGlobalNotes, zonesOfNotes } from '../global-notes-filter';
import { GlobalNoteDto } from '../geocache-notes-types';

function note(partial: Partial<GlobalNoteDto> & { id: number }): GlobalNoteDto {
    return {
        content: '',
        note_type: 'user',
        source: 'user',
        created_at: '2024-01-01T10:00:00Z',
        updated_at: '2024-01-01T10:00:00Z',
        geocache: { id: 1, gc_code: 'GC00001', name: 'Cache', solved: 'not_solved', zone_id: 1, zone_name: 'Zone' },
        ...partial,
    } as GlobalNoteDto;
}

const SAMPLE: GlobalNoteDto[] = [
    note({
        id: 1, content: 'Hypothèse sur le chiffre', note_type: 'hypothesis', updated_at: '2024-03-01T10:00:00Z',
        geocache: { id: 10, gc_code: 'GCALPHA', name: 'Alpha mystère', solved: 'in_progress', zone_id: 1, zone_name: 'Vosges' },
    }),
    note({
        id: 2, content: 'Indice du titre', note_type: 'clue', updated_at: '2024-02-01T10:00:00Z',
        geocache: { id: 11, gc_code: 'GCBETA', name: 'Beta tradi', solved: 'not_solved', zone_id: 1, zone_name: 'Vosges' },
    }),
    note({
        id: 3, content: 'Résultat final N 48', note_type: 'result', updated_at: '2024-01-01T10:00:00Z',
        geocache: { id: 12, gc_code: 'GCGAMMA', name: 'Gamma multi', solved: 'solved', zone_id: 2, zone_name: 'Alsace' },
    }),
];

function testNoFilterReturnsAllSortedByUpdatedDesc(): void {
    const result = filterGlobalNotes(SAMPLE, { ...DEFAULT_GLOBAL_FILTER });
    assert.deepEqual(result.map(n => n.id), [1, 2, 3]);
}

function testCategoryFilter(): void {
    const result = filterGlobalNotes(SAMPLE, { ...DEFAULT_GLOBAL_FILTER, category: 'clue' });
    assert.deepEqual(result.map(n => n.id), [2]);
}

function testHypothesisStatusSubFilter(): void {
    const validated = [note({ id: 5, note_type: 'hypothesis_validated', content: 'validée' }), ...SAMPLE];
    const result = filterGlobalNotes(validated, { ...DEFAULT_GLOBAL_FILTER, category: 'hypothesis', hypothesisStatus: 'hypothesis_validated' });
    assert.deepEqual(result.map(n => n.id), [5]);
}

function testZoneFilter(): void {
    const result = filterGlobalNotes(SAMPLE, { ...DEFAULT_GLOBAL_FILTER, zoneId: 2 });
    assert.deepEqual(result.map(n => n.id), [3]);
}

function testSolvedFilter(): void {
    const result = filterGlobalNotes(SAMPLE, { ...DEFAULT_GLOBAL_FILTER, solved: 'in_progress' });
    assert.deepEqual(result.map(n => n.id), [1]);
}

function testQueryMatchesContentCacheAndZone(): void {
    assert.deepEqual(filterGlobalNotes(SAMPLE, { ...DEFAULT_GLOBAL_FILTER, query: 'chiffre' }).map(n => n.id), [1]);
    // Insensible aux accents : « mystère » trouvé par « mystere ».
    assert.deepEqual(filterGlobalNotes(SAMPLE, { ...DEFAULT_GLOBAL_FILTER, query: 'mystere' }).map(n => n.id), [1]);
    // Code GC.
    assert.deepEqual(filterGlobalNotes(SAMPLE, { ...DEFAULT_GLOBAL_FILTER, query: 'gcgamma' }).map(n => n.id), [3]);
    // Nom de zone.
    assert.deepEqual(filterGlobalNotes(SAMPLE, { ...DEFAULT_GLOBAL_FILTER, query: 'alsace' }).map(n => n.id), [3]);
}

function testCombinedFilters(): void {
    const result = filterGlobalNotes(SAMPLE, { ...DEFAULT_GLOBAL_FILTER, zoneId: 1, solved: 'in_progress', category: 'hypothesis' });
    assert.deepEqual(result.map(n => n.id), [1]);
}

function testSortOrders(): void {
    assert.deepEqual(
        filterGlobalNotes(SAMPLE, { ...DEFAULT_GLOBAL_FILTER, sort: 'updated_asc' }).map(n => n.id),
        [3, 2, 1]
    );
    const byCache = filterGlobalNotes(SAMPLE, { ...DEFAULT_GLOBAL_FILTER, sort: 'cache_name' });
    assert.deepEqual(byCache.map(n => n.geocache.name), ['Alpha mystère', 'Beta tradi', 'Gamma multi']);
}

function testZonesOfNotes(): void {
    assert.deepEqual(zonesOfNotes(SAMPLE), [
        { id: 2, name: 'Alsace' },
        { id: 1, name: 'Vosges' },
    ]);
}

const tests: Array<[string, () => void]> = [
    ['testNoFilterReturnsAllSortedByUpdatedDesc', testNoFilterReturnsAllSortedByUpdatedDesc],
    ['testCategoryFilter', testCategoryFilter],
    ['testHypothesisStatusSubFilter', testHypothesisStatusSubFilter],
    ['testZoneFilter', testZoneFilter],
    ['testSolvedFilter', testSolvedFilter],
    ['testQueryMatchesContentCacheAndZone', testQueryMatchesContentCacheAndZone],
    ['testCombinedFilters', testCombinedFilters],
    ['testSortOrders', testSortOrders],
    ['testZonesOfNotes', testZonesOfNotes],
];

let failures = 0;
for (const [name, fn] of tests) {
    try {
        fn();
        console.log(`  ok ${name}`);
    } catch (error) {
        failures++;
        console.error(`  FAIL ${name}: ${(error as Error).message}`);
    }
}

if (failures > 0) {
    console.error(`${failures} test(s) en échec`);
    process.exit(1);
}
console.log(`${tests.length} tests global-notes-filter passent`);
