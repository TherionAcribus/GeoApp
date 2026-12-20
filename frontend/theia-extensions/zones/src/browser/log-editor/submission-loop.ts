/**
 * Boucle d'envoi d'un lot de logs vers Geocaching.com.
 *
 * Extrait de `geocache-log-editor-widget.tsx` (point 10) : la boucle décide des
 * doublons — quelle cache part, dans quel ordre, quand le lot s'arrête — elle
 * doit donc être testable sans Theia ni DOM. Toute mutation d'état passe par le
 * `SubmissionLoopHost`, que le widget implémente en déléguant à ses méthodes
 * existantes ; les tests le remplacent par un faux.
 *
 * Point de vigilance historique : la boucle itère sur TOUTES les géocaches du
 * widget, pas seulement celles à envoyer — les statuts `ok` et `skip` sont
 * sautés, et les incertaines AUSSI (gelées jusqu'à vérification de
 * l'utilisateur : leur log a pu être créé, les renvoyer serait un doublon).
 */

import { newSubmitOperationId, SubmitLogResult } from './log-submit-network';
import { buildLogSubmissionPayload, LogSubmissionPayload } from './submission-orchestrator';
import { TrackableBatchPlan, TrackableDropTracker, TrackablePayloadEntry } from './trackables';
import { GeocacheListItem, ImagesUploadResult, LogTypeValue, ProblemSubmitStatus } from './types';

/** Progression d'une itération, même forme que `SubmitProgressInfo` du widget. */
export interface SubmissionLoopProgress {
    current: number;
    total: number;
    gcCode: string;
    imagesDone: number;
    imagesTotal: number;
}

/** Issue d'un log pour le sort des dépôts de trackables prévus sur la cache. */
export type DropSettlementOutcome = 'submitted-ok' | 'skipped' | 'alreadyLogged' | 'ambiguous' | 'failed';

/**
 * Ce que la boucle attend de son environnement. Contrat : les callbacks
 * `applyXxx` mutent l'état d'affichage sans composer de message — les messages
 * sont composés ici, ils font partie de la logique d'orchestration. Les mutations
 * doivent être immédiatement visibles des requêtes d'état (`isSubmittedOk`…),
 * la boucle s'en sert dans la même itération (le signalement ne part que derrière
 * un log réussi, détecté par `isSubmittedOk` juste après `applyOk`).
 */
export interface SubmissionLoopHost {
    isSubmittedOk(geocacheId: number): boolean;
    isSkipped(geocacheId: number): boolean;
    /** Résultat incertain non vérifié : la cache est gelée, ni log ni signalement. */
    isUncertain(geocacheId: number): boolean;
    isProblemPending(geocacheId: number): boolean;
    isStopRequested(): boolean;
    imagesCountFor(geocacheId: number): number;
    logTypeFor(geocacheId: number): LogTypeValue;
    resolvedTextFor(geocacheId: number): string;
    isFavorite(geocacheId: number): boolean;

    setProgress(progress: SubmissionLoopProgress): void;
    /** Fin d'itération ou événement intermédiaire : l'affichage se rafraîchit. */
    iterationDone(): void;

    uploadImages(geocacheId: number, onProgress: (done: number, total: number) => void): Promise<ImagesUploadResult>;
    askImageFailureDecision(gc: GeocacheListItem, upload: ImagesUploadResult): Promise<'send' | 'send-all' | 'skip'>;
    submitLog(geocacheId: number, payload: LogSubmissionPayload): Promise<SubmitLogResult>;
    settleDrops(gc: GeocacheListItem, tracker: TrackableDropTracker, outcome: DropSettlementOutcome): Promise<void>;
    sendProblemReport(gc: GeocacheListItem): Promise<ProblemSubmitStatus>;

    applyImageSkip(gc: GeocacheListItem, failedCount: number): void;
    /** `logType` est celui capturé avant l'envoi, pas relu : il peut avoir changé en vol. */
    applyOk(gc: GeocacheListItem, result: SubmitLogResult, logType: LogTypeValue): void | Promise<void>;
    applyAlreadyLogged(gc: GeocacheListItem, result: SubmitLogResult): void;
    applyUncertain(gc: GeocacheListItem, error: string | undefined): void;
    applyFailed(gc: GeocacheListItem, error: string | undefined): void;

    warn(message: string): void;
}

/** Ce dont la boucle a besoin pour tourner, figé au départ du lot. */
export interface SubmissionLoopInput {
    /** Toutes les géocaches du lot, dans l'ordre d'affichage. */
    geocaches: GeocacheListItem[];
    /** Celles qui doivent réellement partir (pour le total de la progression). */
    toSubmit: GeocacheListItem[];
    logDate: string;
    trackablePlan: TrackableBatchPlan;
}

/** Bilan de la boucle : le widget compose ensuite ses messages de fin de lot. */
export interface SubmissionLoopOutcome {
    ok: number;
    failed: number;
    uncertain: number;
    processed: number;
    problemCounts: { ok: number; failed: number; uncertain: number };
    submittedCodes: string[];
    trackablesSent: boolean;
    /** Entrées TB parties dans un log qui existe (ou peut exister) côté site. */
    sentTrackableEntries: Record<number, TrackablePayloadEntry[]>;
    dropTracker: TrackableDropTracker;
    /** Le lot s'est arrêté sur une session expirée, pas sur son terme naturel. */
    authInterrupted: boolean;
}

/**
 * Envoie le lot, une géocache à la fois. Jamais de coupure en plein vol : un
 * arrêt demandé ou une session expirée interrompent le lot ENTRE deux caches.
 */
export async function runSubmissionLoop(
    host: SubmissionLoopHost,
    input: SubmissionLoopInput
): Promise<SubmissionLoopOutcome> {
    let ok = 0;
    let failed = 0;
    let uncertain = 0;
    let processed = 0;
    const problemCounts = { ok: 0, failed: 0, uncertain: 0 };
    /** "Envoyer sans les photos" appliqué au reste du lot : on ne redemande plus. */
    let sendWithoutImagesForBatch = false;
    const submittedCodes: string[] = [];
    const dropTracker = new TrackableDropTracker(input.trackablePlan);
    let trackablesSent = false;
    const sentTrackableEntries: Record<number, TrackablePayloadEntry[]> = {};
    let authInterrupted = false;

    for (const gc of input.geocaches) {
        if (host.isUncertain(gc.id)) {
            // Gelée jusqu'à vérification sur Geocaching.com : le log a pu être
            // créé — ni renvoi aveugle, ni signalement chaîné sur un log non confirmé.
            continue;
        }
        if (host.isSubmittedOk(gc.id) || host.isSkipped(gc.id)) {
            // Log principal déjà parti, ou pas de log principal : reste peut-être un signalement.
            if (!host.isStopRequested() && host.isProblemPending(gc.id)) {
                problemCounts[await host.sendProblemReport(gc)] += 1;
                host.iterationDone();
            }
            continue;
        }
        // Arrêt demandé : on ne coupe jamais une géocache en plein vol (photos déjà
        // uploadées, log peut-être posté), on s'arrête entre deux itérations.
        if (host.isStopRequested()) {
            break;
        }
        processed += 1;
        host.setProgress({
            current: processed,
            total: input.toSubmit.length,
            gcCode: gc.gc_code,
            imagesDone: 0,
            imagesTotal: host.imagesCountFor(gc.id),
        });

        const logTypeForGc = host.logTypeFor(gc.id);

        const upload = await host.uploadImages(gc.id, (done, total) => {
            host.setProgress({
                current: processed,
                total: input.toSubmit.length,
                gcCode: gc.gc_code,
                imagesDone: done,
                imagesTotal: total,
            });
        });
        if (upload.failed > 0 && !sendWithoutImagesForBatch) {
            const decision = await host.askImageFailureDecision(gc, upload);
            if (decision === 'send-all') {
                sendWithoutImagesForBatch = true;
            } else if (decision === 'skip') {
                failed += 1;
                host.applyImageSkip(gc, upload.failed);
                host.warn(`${gc.gc_code} - log non envoyé (${upload.failed} photo(s) en échec)`);
                // Cible sautée : les dépôts prévus ici n'ont pas eu lieu.
                await host.settleDrops(gc, dropTracker, 'skipped');
                host.iterationDone();
                continue;
            }
        }
        // Entrées ajustées au réel : un dépôt non confirmé sur une cible déjà
        // passée remet le TB « en main » (none) au lieu de le faire disparaître.
        const trackableEntries = dropTracker.effectiveEntries(gc.id);
        const payload = buildLogSubmissionPayload(
            host.resolvedTextFor(gc.id),
            input.logDate,
            logTypeForGc,
            host.isFavorite(gc.id),
            upload.guids,
            trackableEntries,
            // Un identifiant par cache et par lot : les deux essais de la retry
            // le partagent (le backend rejoue alors la réponse du premier au
            // lieu de poster un doublon), un nouveau clic en génère un autre.
            newSubmitOperationId(gc.gc_code)
        );

        dropTracker.markSubmitted(gc.id);
        const result = await host.submitLog(gc.id, payload);
        if (result.ok) {
            ok += 1;
            submittedCodes.push(gc.gc_code);
            if (trackableEntries.some(entry => entry.action !== 'none')) {
                trackablesSent = true;
            }
            sentTrackableEntries[gc.id] = trackableEntries;
            await host.settleDrops(gc, dropTracker, 'submitted-ok');
            await host.applyOk(gc, result, logTypeForGc);
        } else if (result.alreadyLogged) {
            host.applyAlreadyLogged(gc, result);
            const logTypeLabel = result.alreadyLoggedLogType === 'dnf'
                ? 'DNF'
                : result.alreadyLoggedLogType === 'note'
                    ? 'note'
                    : 'Found it';
            host.warn(`${gc.gc_code} - déjà loguée (${logTypeLabel}, ignorée)`);
            // Le log existe côté site : les entrées TB envoyées ont pu y figurer.
            // Le log existant a pu être le nôtre (essai coupé) : tranché par l'inventaire distant.
            sentTrackableEntries[gc.id] = trackableEntries;
            await host.settleDrops(gc, dropTracker, 'alreadyLogged');
        } else if (result.ambiguous) {
            // Le log a pu être créé malgré l'absence de réponse : la cache n'est
            // PAS en échec — un échec repartirait au prochain « Envoyer » — mais
            // « incertain », hors de tout renvoi aveugle. L'utilisateur vérifie
            // sur la page de la cache, puis laisse tel quel ou réarme à la main.
            uncertain += 1;
            host.applyUncertain(gc, result.error);
            host.warn(`${gc.gc_code} - résultat incertain : le log a peut-être été créé, vérifiez sur la page de la cache`);
            sentTrackableEntries[gc.id] = trackableEntries;
            await host.settleDrops(gc, dropTracker, 'ambiguous');
        } else {
            failed += 1;
            host.applyFailed(gc, result.error);
            host.warn(`${gc.gc_code} - échec${result.error ? ` (${result.error})` : ''}`);
            await host.settleDrops(gc, dropTracker, 'failed');
        }

        // Session expirée : rien n'est parti pour cette cache, et toutes les
        // suivantes échoueraient à l'identique. On arrête le lot ici — entre deux
        // caches, comme pour un arrêt demandé — plutôt que de produire 20 échecs
        // génériques : la reconnexion est le seul geste utile.
        if (result.notAuthenticated) {
            host.warn("Session Geocaching.com expirée : lot interrompu. Reconnectez-vous, puis relancez l'envoi.");
            authInterrupted = true;
            break;
        }

        // Comme c:geo : le signalement part après le log principal, et seulement s'il a réussi
        // (ou si Geocaching.com en a déjà un : la cache est alors passée en « Ne pas loguer »).
        if ((host.isSubmittedOk(gc.id) || host.isSkipped(gc.id)) && host.isProblemPending(gc.id)) {
            problemCounts[await host.sendProblemReport(gc)] += 1;
        }

        host.iterationDone();
    }

    return {
        ok,
        failed,
        uncertain,
        processed,
        problemCounts,
        submittedCodes,
        trackablesSent,
        sentTrackableEntries,
        dropTracker,
        authInterrupted,
    };
}
