/**
 * Journal de la géocache : regroupement des types, propriétaire, recherche
 * sans accents et faits affichés en bandeau. Le cas d'origine — un « Did not
 * find » compté comme « Found » par un `includes('found')` — ne doit plus
 * pouvoir revenir.
 */
import * as assert from 'assert/strict';
import {
    isOwnerLog,
    journalSummary,
    logKind,
    logTypeLabel,
    matchesJournal,
} from '../log-journal';
import type { GeocacheLogDto } from '../geocache-logs-types';

function log(partial: Partial<GeocacheLogDto> & Pick<GeocacheLogDto, 'log_type'>): GeocacheLogDto {
    return {
        id: partial.id ?? Math.floor(Math.random() * 1e9),
        external_id: 'GLX',
        author: 'Quelqu\'un',
        text: 'texte',
        date: '2025-01-01T00:00:00',
        is_favorite: false,
        created_at: null,
        ...partial
    };
}

function testDnfIsNotFound(): void {
    for (const t of ['Did not find', "Didn't find it", 'DNF', 'did not find it', 'Not found']) {
        assert.equal(logKind(t), 'dnf', t);
    }
    assert.notEqual(logKind('Found it'), 'dnf');
    assert.equal(logKind('Found'), 'found');
    assert.equal(logKind('Attended'), 'found');
    assert.equal(logKind('Webcam Photo Taken'), 'found');
}

function testMaintenanceKinds(): void {
    assert.equal(logKind('Needs Maintenance'), 'maintenance');
    assert.equal(logKind('Owner Maintenance'), 'maintenance');
    assert.equal(logKind('Needs Archived'), 'maintenance');
    assert.equal(logKind('Write note'), 'note');
    assert.equal(logKind('Temporarily Disabled'), 'other');
}

function testTypeLabels(): void {
    assert.equal(logTypeLabel('Did not find'), 'Pas trouvée');
    assert.equal(logTypeLabel('Needs Archived'), 'Archivage demandé');
    assert.equal(logTypeLabel('Type Exotique'), 'Type Exotique');
}

function testOwnerMatching(): void {
    const l = log({ log_type: 'Found it', author: 'Proprio', author_guid: 'GUID-A' });
    // GUID présent des deux côtés : le nom ne tranche pas.
    assert.equal(isOwnerLog(l, 'Autre Nom', 'GUID-A'), true);
    assert.equal(isOwnerLog(l, 'Proprio', 'GUID-B'), false);
    // Sans GUID côté log : repli sur le nom, casse ignorée, accents comptés.
    assert.equal(isOwnerLog(log({ log_type: 'Note', author: ' PROPRIO ', author_guid: undefined }), 'proprio', undefined), true);
    assert.equal(isOwnerLog(log({ log_type: 'Note', author: 'Stéphane' }), 'Stephane', undefined), false);
    assert.equal(isOwnerLog(log({ log_type: 'Note', author: 'X' }), undefined, undefined), false);
}

function testMatchesFiltersAndAccents(): void {
    const l = log({ log_type: 'Found it', author: 'Élodie', text: 'Superbe fôret' });
    assert.equal(matchesJournal(l, 'found', '', 'X', 'G'), true);
    assert.equal(matchesJournal(l, 'dnf', '', 'X', 'G'), false);
    assert.equal(matchesJournal(l, 'all', 'elodie', undefined, undefined), true);
    assert.equal(matchesJournal(l, 'all', 'foret', undefined, undefined), true);
    const photo = log({ log_type: 'Note', images: [{ title: 'le hêtre', description: '' } as any] });
    assert.equal(matchesJournal(photo, 'photos', 'hetre', undefined, undefined), true);
    assert.equal(matchesJournal(photo, 'photos', '', undefined, undefined), true);
    assert.equal(matchesJournal(log({ log_type: 'Note' }), 'photos', '', undefined, undefined), false);
}

function testSummaryCounts(): void {
    // Plus récent d'abord : DNF, note, DNF, Found, Owner Maintenance, Needs Maintenance
    const logs = [
        log({ log_type: 'Did not find', author: 'A', date: '2025-06-01' }),
        log({ log_type: 'Write note', author: 'B', date: '2025-05-01' }),
        log({ log_type: 'Did not find', author: 'C', date: '2025-04-01' }),
        log({ log_type: 'Found it', author: 'Friend', is_friend_log: true, date: '2025-03-01' }),
        log({ log_type: 'Owner Maintenance', author: 'Proprio', author_guid: 'GUID-P', date: '2025-02-01' }),
        log({ log_type: 'Needs Maintenance', author: 'D', date: '2025-01-01' }),
        log({ log_type: 'Found it', author: 'Friend', is_friend_log: true, date: '2024-12-01' }),
        log({ log_type: 'Found it', author: '', is_friend_log: true, date: null }),
    ];
    const s = journalSummary(logs, 'Proprio', 'GUID-P');
    assert.equal(s.foundCount, 3);
    assert.equal(s.dnfCount, 2);
    assert.equal(s.noteCount, 1);
    assert.equal(s.maintenanceCount, 2);
    // 1 DNF en tête avant la note, puis un autre DNF : la série court tant
    // qu'aucune trouvaille n'est vue — notes et autres n'interrompent pas.
    assert.equal(s.consecutiveDnf, 2);
    assert.equal(s.latestFound, '2025-03-01');
    assert.equal(s.latestDnf, '2025-06-01');
    assert.equal(s.latestOwnerMaintenance, '2025-02-01');
    assert.equal(s.latestMaintenanceRequest, '2025-01-01');
    // Deux trouvailles du même ami + un ami sans nom ne comptent qu'une fois.
    assert.equal(s.friendFinders, 1);
    assert.equal(s.friendLogs, 3);
    assert.equal(s.ownerCount, 1);
}

function testArchiveNotMaintenanceRequest(): void {
    const s = journalSummary([
        log({ log_type: 'Needs Archived', author: 'D', date: '2025-02-01' }),
        log({ log_type: 'Needs Maintenance', author: 'E', date: '2025-01-01' }),
    ]);
    assert.equal(s.latestArchiveRequest, '2025-02-01');
    assert.equal(s.latestMaintenanceRequest, '2025-01-01');
    // Un archivage seul ne doit pas se faire passer pour une demande d'entretien.
    const s2 = journalSummary([log({ log_type: 'Needs Archived', date: '2025-02-01' })]);
    assert.equal(s2.latestArchiveRequest, '2025-02-01');
    assert.equal(s2.latestMaintenanceRequest, undefined);
    assert.equal(s2.maintenanceCount, 1);
}

function testSummaryGuards(): void {
    const s = journalSummary([
        log({ log_type: 'Note', author: '', text: '', date: null }),
    ]);
    assert.equal(s.loadedCount, 1);
    assert.equal(s.consecutiveDnf, 0);
    assert.equal(s.latestFound, undefined);
    assert.equal(journalSummary([]).loadedCount, 0);
}

testDnfIsNotFound();
testMaintenanceKinds();
testTypeLabels();
testOwnerMatching();
testMatchesFiltersAndAccents();
testSummaryCounts();
testSummaryGuards();
testArchiveNotMaintenanceRequest();

console.log('log-journal.test.ts OK');
