/**
 * Signalements (Needs Maintenance / Needs Archived) : règles de compatibilité,
 * texte proposé, ce qui reste à envoyer, restauration depuis un brouillon.
 */
import * as assert from 'assert/strict';
import {
    defaultProblemText,
    describePendingProblems,
    describeProblemOutcome,
    getProblemCategory,
    isProblemPending,
    problemCategoryRefusal,
    sanitizeProblemReports,
    validateProblemReports,
    submitProblemReport,
} from '../log-editor/problem-report';
import { GeocacheListItem, LogTypeValue, ProblemReport, ProblemSubmitStatus } from '../log-editor/types';

function gc(id: number, cacheType = 'Traditional Cache'): GeocacheListItem {
    return { id, gc_code: `GC${id}`, name: `Cache ${id}`, cache_type: cacheType };
}

function testRefusals(): void {
    // Comme c:geo : pas de « disparue » sur une trouvaille, pas de carnet sur un DNF.
    assert.ok(problemCategoryRefusal('missing', 'found', 'Traditional Cache'));
    assert.equal(problemCategoryRefusal('missing', 'dnf', 'Traditional Cache'), undefined);
    assert.ok(problemCategoryRefusal('logFull', 'dnf', 'Traditional Cache'));
    assert.ok(problemCategoryRefusal('damaged', 'found', 'Virtual Cache'));
    assert.equal(problemCategoryRefusal('needsMaintenance', 'skip', 'Webcam Cache'), undefined);
    assert.equal(getProblemCategory('archive').logTypeLabel, 'Needs Archived');
}

function testDefaultText(): void {
    assert.equal(defaultProblemText('logFull'), 'Le carnet de logs est plein.');
    assert.equal(defaultProblemText('logFull', { logFull: '  Logbook full, merci !  ' }), 'Logbook full, merci !');
    // Une valeur vide dans les préférences ne remplace pas le texte par défaut.
    assert.equal(defaultProblemText('logFull', { logFull: '   ' }), 'Le carnet de logs est plein.');
}

function testPending(): void {
    const report: ProblemReport = { category: 'needsMaintenance', text: 'x' };
    assert.ok(isProblemPending(report, undefined));
    assert.ok(isProblemPending(report, 'failed'));
    // Parti, ou peut-être parti : jamais renvoyé automatiquement.
    assert.ok(!isProblemPending(report, 'ok'));
    assert.ok(!isProblemPending(report, 'uncertain'));
    assert.ok(!isProblemPending(undefined, undefined));
}

function testValidation(): void {
    const caches = [gc(1), gc(2), gc(3), gc(4)];
    const reports: Record<number, ProblemReport> = {
        1: { category: 'missing', text: 'Disparue ?' },
        2: { category: 'needsMaintenance', text: '   ' },
        3: { category: 'logFull', text: 'Plein' },
        4: { category: 'missing', text: 'Déjà parti' },
    };
    const status: Record<number, ProblemSubmitStatus> = { 4: 'ok' };
    const types: Record<number, LogTypeValue> = { 1: 'found', 2: 'found', 3: 'found', 4: 'found' };
    const issues = validateProblemReports(caches, reports, status, id => types[id]);
    assert.deepEqual(issues.map(i => i.gc.id), [1, 2]);
}

function testSummaryLines(): void {
    const caches = [gc(1), gc(2), gc(3)];
    const reports: Record<number, ProblemReport> = {
        1: { category: 'needsMaintenance', text: 'a' },
        2: { category: 'archive', text: 'b' },
        3: { category: 'logWet', text: 'c' },
    };
    assert.equal(
        describePendingProblems(caches, reports, { 3: 'ok' }),
        '⚠️ Signalements : 1 × Needs Maintenance, 1 × Needs Archived — publics, le propriétaire est prévenu'
    );
    assert.equal(describePendingProblems(caches, {}, {}), undefined);
    assert.equal(describeProblemOutcome({ ok: 2, failed: 0, uncertain: 1 }),
        'Signalements : 2 envoyés, 1 à vérifier sur la page de la cache.');
    assert.equal(describeProblemOutcome({ ok: 0, failed: 0, uncertain: 0 }), undefined);
}

function testSanitize(): void {
    const restored = sanitizeProblemReports({
        reports: { 1: { category: 'logFull', text: 'Plein' }, 2: { category: 'inconnue', text: 'x' }, 9: { category: 'other', text: 'y' } },
        status: { 1: 'uncertain', 2: 'bizarre' },
        references: { 1: 'GLNM1', 9: 'GLX' },
    }, new Set([1, 2]));
    assert.deepEqual(restored, {
        reports: { 1: { category: 'logFull', text: 'Plein' } },
        status: { 1: 'uncertain' },
        references: { 1: 'GLNM1' },
    });
    assert.deepEqual(sanitizeProblemReports(undefined, new Set([1])), { reports: {}, status: {}, references: {} });
}


// -- Classification réseau du signalement -----------------------------------------

// Le module utilise les globaux du navigateur : minuteurs et fetch.
(global as any).window = (global as any).window || { setTimeout, clearTimeout };

function jsonResponse(status: number, body: unknown): Response {
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

async function reportWith(responder: () => Promise<Response>) {
    const original = (global as any).fetch;
    (global as any).fetch = () => responder();
    try {
        return await submitProblemReport('http://backend', 42, {
            category: 'needsMaintenance', text: 'Cassé', date: '2026-07-26', mainLogType: 'found',
        });
    } finally {
        (global as any).fetch = original;
    }
}

async function testNetworkClassification(): Promise<void> {
    // Succès — direct ou réconcilié, même contrat : log_reference_code au premier niveau.
    const ok = await reportWith(async () => jsonResponse(200, {
        submitted: true, log_reference_code: '1336648440', reconciled: 'confirmed',
    }));
    assert.equal(ok.status, 'ok');
    assert.equal(ok.logReferenceCode, '1336648440');

    // GC_SUBMIT_FAILED : la relecture du logbook prouve que rien n'a été créé —
    // échec FERME malgré la réponse incomprise, jamais uncertain.
    const absent = await reportWith(async () => jsonResponse(502, {
        error: 'no matching log', error_code: 'GC_SUBMIT_FAILED', reconciled: 'absent',
    }));
    assert.equal(absent.status, 'failed');
    assert.match(absent.error || '', /rien n'a été créé/);

    // L'incertain reste incertain : jamais de renvoi à l'aveugle.
    const uncertain = await reportWith(async () => jsonResponse(502, {
        error: 'x', error_code: 'GC_UNRECOGNIZED_RESPONSE',
    }));
    assert.equal(uncertain.status, 'uncertain');
}

async function run(): Promise<void> {
    await testNetworkClassification();
    testRefusals();
    testDefaultText();
    testPending();
    testValidation();
    testSummaryLines();
    testSanitize();
    console.log('problem-report tests passed');
}

run().catch(error => {
    console.error(error);
    process.exit(1);
});

