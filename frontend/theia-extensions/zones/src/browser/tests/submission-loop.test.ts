/**
 * Tests de la boucle d'envoi extraite (log-editor/submission-loop.ts).
 *
 * C'est cette boucle qui décide des doublons : quelle cache part, dans quel
 * ordre, quand le lot s'arrête. Le contrat le plus important — verrouillé ici —
 * est le gel des caches incertaines : leur log a pu être créé, les renvoyer à
 * l'aveugle dans un lot suivant serait un doublon. (La boucle itère sur TOUTES
 * les géocaches du widget : avant l'extraction, seules `ok`/`skip` étaient
 * sautées et une incertaine repartait dès qu'une autre cache était envoyable.)
 */
import * as assert from 'assert/strict';
import { runSubmissionLoop, SubmissionLoopHost } from '../log-editor/submission-loop';
import { LogSubmissionPayload } from '../log-editor/submission-orchestrator';
import { SubmitLogResult } from '../log-editor/log-submit-network';
import { TrackableBatchPlan } from '../log-editor/trackables';
import { GeocacheListItem, ImagesUploadResult, LogTypeValue, ProblemSubmitStatus } from '../log-editor/types';

function gc(id: number): GeocacheListItem {
    return { id, gc_code: `GC${id}`, name: `Cache ${id}` } as GeocacheListItem;
}

function emptyPlan(): TrackableBatchPlan {
    return { entries: new Map(), positions: new Map(), drops: [] };
}

const NO_IMAGES: ImagesUploadResult = { guids: [], total: 0, failed: 0 };

/** Faux hôte enregistreur : chaque test le configure à sa main. */
class FakeHost implements SubmissionLoopHost {
    readonly events: string[] = [];
    readonly submissions: Array<{ id: number; payload: LogSubmissionPayload }> = [];
    readonly warnings: string[] = [];
    readonly progressEvents: Array<{ current: number; total: number }> = [];
    readonly problemReports: number[] = [];
    readonly settledDrops: Array<{ id: number; outcome: string }> = [];
    askCount = 0;

    submittedOk = new Set<number>();
    skipped = new Set<number>();
    uncertain = new Set<number>();
    problemsPending = new Set<number>();
    stopRequested = false;
    /** Déclenche l'arrêt pendant l'envoi de cette géocache. */
    stopDuringGeocache: number | undefined;
    submitResults: Record<number, SubmitLogResult> = {};
    imageResults: Record<number, ImagesUploadResult> = {};
    imageDecision: 'send' | 'send-all' | 'skip' = 'send';
    problemStatus: ProblemSubmitStatus = 'ok';

    isSubmittedOk(id: number): boolean { return this.submittedOk.has(id); }
    isSkipped(id: number): boolean { return this.skipped.has(id); }
    isUncertain(id: number): boolean { return this.uncertain.has(id); }
    isProblemPending(id: number): boolean { return this.problemsPending.has(id); }
    isStopRequested(): boolean { return this.stopRequested; }
    imagesCountFor(): number { return 0; }
    logTypeFor(): LogTypeValue { return 'found'; }
    resolvedTextFor(): string { return 'TFTC'; }
    isFavorite(): boolean { return false; }

    setProgress(progress: { current: number; total: number }): void {
        this.progressEvents.push({ current: progress.current, total: progress.total });
    }
    iterationDone(): void { /* rien à tester ici */ }

    async uploadImages(id: number): Promise<ImagesUploadResult> {
        return this.imageResults[id] ?? NO_IMAGES;
    }
    async askImageFailureDecision(): Promise<'send' | 'send-all' | 'skip'> {
        this.askCount += 1;
        return this.imageDecision;
    }
    async submitLog(id: number, payload: LogSubmissionPayload): Promise<SubmitLogResult> {
        this.submissions.push({ id, payload });
        if (this.stopDuringGeocache === id) {
            this.stopRequested = true;
        }
        return this.submitResults[id] ?? { ok: true, logReferenceCode: `GL${id}` };
    }
    async settleDrops(geocache: GeocacheListItem, _tracker: unknown, outcome: string): Promise<void> {
        this.settledDrops.push({ id: geocache.id, outcome });
        this.events.push(`settle:${geocache.id}:${outcome}`);
    }
    async sendProblemReport(geocache: GeocacheListItem): Promise<ProblemSubmitStatus> {
        this.problemReports.push(geocache.id);
        return this.problemStatus;
    }

    // Comme le vrai widget, les mutations sont immédiatement visibles des requêtes
    // d'état — la boucle s'en sert (signalement derrière un log réussi, etc.).
    applyImageSkip(geocache: GeocacheListItem): void { this.events.push(`imageSkip:${geocache.id}`); }
    applyOk(geocache: GeocacheListItem): void {
        this.events.push(`applyOk:${geocache.id}`);
        this.submittedOk.add(geocache.id);
    }
    applyAlreadyLogged(geocache: GeocacheListItem): void {
        this.events.push(`alreadyLogged:${geocache.id}`);
        this.skipped.add(geocache.id);
    }
    applyUncertain(geocache: GeocacheListItem): void {
        this.events.push(`uncertain:${geocache.id}`);
        this.uncertain.add(geocache.id);
    }
    applyFailed(geocache: GeocacheListItem): void { this.events.push(`failed:${geocache.id}`); }
    warn(message: string): void { this.warnings.push(message); }
}

function inputFor(count: number, plan = emptyPlan()) {
    const geocaches = Array.from({ length: count }, (_, i) => gc(i + 1));
    return { geocaches, toSubmit: geocaches, logDate: '2026-07-26', trackablePlan: plan };
}

async function testSubmitsCachesInOrder(): Promise<void> {
    const host = new FakeHost();
    const outcome = await runSubmissionLoop(host as SubmissionLoopHost, inputFor(3));

    assert.deepEqual(host.submissions.map(s => s.id), [1, 2, 3]);
    assert.equal(outcome.ok, 3);
    assert.equal(outcome.failed, 0);
    assert.deepEqual(outcome.submittedCodes, ['GC1', 'GC2', 'GC3']);
}

async function testUncertainCachesAreFrozen(): Promise<void> {
    /** LE verrou anti-doublon : une cache incertaine n'est jamais renvoyée à l'aveugle. */
    const host = new FakeHost();
    host.uncertain.add(2);
    host.problemsPending.add(2);

    const outcome = await runSubmissionLoop(host as SubmissionLoopHost, inputFor(3));

    assert.deepEqual(host.submissions.map(s => s.id), [1, 3], 'la cache incertaine ne doit pas partir');
    assert.ok(!host.problemReports.includes(2), 'ni signalement chaîné sur un log non confirmé');
    assert.equal(outcome.ok, 2);
}

async function testOkAndSkippedCachesGetTheirProblemReportsOnly(): Promise<void> {
    const host = new FakeHost();
    host.submittedOk.add(1);
    host.skipped.add(2);
    host.problemsPending.add(1);
    host.problemsPending.add(2);

    await runSubmissionLoop(host as SubmissionLoopHost, inputFor(3));

    assert.deepEqual(host.submissions.map(s => s.id), [3]);
    assert.deepEqual(host.problemReports.sort(), [1, 2]);
}

async function testAmbiguousResultCountsUncertainAndTheBatchContinues(): Promise<void> {
    const host = new FakeHost();
    host.submitResults[1] = { ok: false, ambiguous: true, error: 'Résultat distant incertain' };

    const outcome = await runSubmissionLoop(host as SubmissionLoopHost, inputFor(2));

    assert.equal(outcome.uncertain, 1);
    assert.equal(outcome.ok, 1, 'la cache suivante part normalement');
    assert.deepEqual(host.submissions.map(s => s.id), [1, 2]);
    assert.ok(host.events.includes('uncertain:1'));
}

async function testNotAuthenticatedStopsTheBatchBetweenCaches(): Promise<void> {
    const host = new FakeHost();
    host.submitResults[1] = { ok: false, notAuthenticated: true, error: 'Session expirée' };

    const outcome = await runSubmissionLoop(host as SubmissionLoopHost, inputFor(3));

    assert.deepEqual(host.submissions.map(s => s.id), [1], 'rien après la session expirée');
    assert.equal(outcome.authInterrupted, true);
    assert.ok(host.warnings.some(w => w.includes('Session Geocaching.com expirée')));
}

async function testStopRequestedBreaksBetweenCaches(): Promise<void> {
    const host = new FakeHost();
    host.stopDuringGeocache = 1;

    const outcome = await runSubmissionLoop(host as SubmissionLoopHost, inputFor(3));

    assert.deepEqual(host.submissions.map(s => s.id), [1], 'la cache en vol finit, les suivantes ne partent pas');
    assert.equal(outcome.ok, 1);
}

async function testImageFailureSkipDoesNotSubmit(): Promise<void> {
    const host = new FakeHost();
    host.imageResults[1] = { guids: [], total: 2, failed: 2 };
    host.imageDecision = 'skip';

    const outcome = await runSubmissionLoop(host as SubmissionLoopHost, inputFor(2));

    assert.deepEqual(host.submissions.map(s => s.id), [2], 'la cible sautée ne part pas');
    assert.equal(outcome.failed, 1);
    assert.ok(host.events.includes('imageSkip:1'));
    assert.deepEqual(host.settledDrops.filter(d => d.id === 1).map(d => d.outcome), ['skipped']);
}

async function testSendAllAppliesToTheRestOfTheBatch(): Promise<void> {
    const host = new FakeHost();
    host.imageResults[1] = { guids: [], total: 1, failed: 1 };
    host.imageResults[2] = { guids: [], total: 1, failed: 1 };
    host.imageDecision = 'send-all';

    const outcome = await runSubmissionLoop(host as SubmissionLoopHost, inputFor(2));

    assert.equal(host.askCount, 1, 'on ne redemande pas pour les caches suivantes');
    assert.equal(outcome.ok, 2, 'les deux partent sans leurs photos');
}

async function testProblemReportFollowsSuccessfulLogsOnly(): Promise<void> {
    const host = new FakeHost();
    host.problemsPending.add(1);
    host.problemsPending.add(2);
    host.submitResults[2] = { ok: false, error: 'refusé' };

    await runSubmissionLoop(host as SubmissionLoopHost, inputFor(2));

    assert.deepEqual(host.problemReports, [1], 'pas de signalement derrière un échec ferme');
}

async function testNoProblemReportBehindAnUncertainLog(): Promise<void> {
    const host = new FakeHost();
    host.problemsPending.add(1);
    host.submitResults[1] = { ok: false, ambiguous: true, error: 'incertain' };

    await runSubmissionLoop(host as SubmissionLoopHost, inputFor(1));

    assert.deepEqual(host.problemReports, [], 'un log au sort incertain ne déclenche pas le signalement');
}

async function testAlreadyLoggedIsNeitherOkNorFailed(): Promise<void> {
    const host = new FakeHost();
    host.submitResults[1] = { ok: false, alreadyLogged: true, alreadyLoggedLogType: 'found', foundDate: '2026-07-20' };

    const outcome = await runSubmissionLoop(host as SubmissionLoopHost, inputFor(1));

    assert.equal(outcome.ok, 0);
    assert.equal(outcome.failed, 0);
    assert.equal(outcome.uncertain, 0);
    assert.ok(host.events.includes('alreadyLogged:1'));
    assert.deepEqual(host.settledDrops.filter(d => d.id === 1).map(d => d.outcome), ['alreadyLogged']);
}

async function testPayloadCarriesTheRightFieldsAndUniqueOperationIds(): Promise<void> {
    const host = new FakeHost();
    await runSubmissionLoop(host as SubmissionLoopHost, inputFor(2));

    const [first, second] = host.submissions;
    assert.equal(first.payload.text, 'TFTC');
    assert.equal(first.payload.date, '2026-07-26');
    assert.equal(first.payload.logType, 'found');
    assert.ok(first.payload.operationId?.startsWith('log-GC1-'));
    assert.ok(second.payload.operationId?.startsWith('log-GC2-'));
    assert.notEqual(first.payload.operationId, second.payload.operationId);
}

async function testProgressIsReportedPerCache(): Promise<void> {
    const host = new FakeHost();
    await runSubmissionLoop(host as SubmissionLoopHost, inputFor(3));

    const starts = host.progressEvents.filter(p => p.total === 3);
    assert.ok(starts.some(p => p.current === 1));
    assert.ok(starts.some(p => p.current === 3));
}

async function testDropSettlementFollowsTheLogOutcome(): Promise<void> {
    const host = new FakeHost();
    host.submitResults[2] = { ok: false, error: 'refusé' };

    await runSubmissionLoop(host as SubmissionLoopHost, inputFor(2));

    assert.deepEqual(host.settledDrops.map(d => d.outcome), ['submitted-ok', 'failed']);
}

async function testSettlePrecedesApplyOkLikeTheOriginalLoop(): Promise<void> {
    /** Ordre historique : le sort des dépôts est tranché avant l'application du statut. */
    const host = new FakeHost();
    await runSubmissionLoop(host as SubmissionLoopHost, inputFor(1));

    assert.deepEqual(host.events, ['settle:1:submitted-ok', 'applyOk:1']);
}

async function run(): Promise<void> {
    await testSubmitsCachesInOrder();
    await testUncertainCachesAreFrozen();
    await testOkAndSkippedCachesGetTheirProblemReportsOnly();
    await testAmbiguousResultCountsUncertainAndTheBatchContinues();
    await testNotAuthenticatedStopsTheBatchBetweenCaches();
    await testStopRequestedBreaksBetweenCaches();
    await testImageFailureSkipDoesNotSubmit();
    await testSendAllAppliesToTheRestOfTheBatch();
    await testProblemReportFollowsSuccessfulLogsOnly();
    await testNoProblemReportBehindAnUncertainLog();
    await testAlreadyLoggedIsNeitherOkNorFailed();
    await testPayloadCarriesTheRightFieldsAndUniqueOperationIds();
    await testProgressIsReportedPerCache();
    await testDropSettlementFollowsTheLogOutcome();
    await testSettlePrecedesApplyOkLikeTheOriginalLoop();
    console.log('submission-loop tests passed');
}

run().catch(error => {
    console.error(error);
    process.exit(1);
});
