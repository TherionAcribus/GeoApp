/**
 * Traduction des outcomes d'envoi automatique de coordonnées corrigées
 * (champ `auto_push` des réponses de mutation) en messages utilisateur.
 * Pur, sans dépendance UI, donc testable.
 */

export interface AutoPushOutcome {
    attempted?: boolean;
    ok?: boolean;
    error?: string;
    will_retry?: boolean;
}

export interface AutoPushMessage {
    kind: 'info' | 'warn';
    text: string;
}

/** Décrit l'outcome d'un envoi automatique déclenché par une mutation.
 * undefined si la réponse ne porte pas d'auto_push abouti. */
export function describeAutoPushOutcome(response: unknown): AutoPushMessage | undefined {
    if (!response || typeof response !== 'object') {
        return undefined;
    }
    const outcome = (response as { auto_push?: AutoPushOutcome }).auto_push;
    if (!outcome || !outcome.attempted) {
        return undefined;
    }
    if (outcome.ok) {
        return { kind: 'info', text: 'Coordonnées corrigées envoyées automatiquement vers Geocaching.com' };
    }
    const detail = outcome.error ? ` (${outcome.error})` : '';
    return {
        kind: 'warn',
        text: `Échec de l'envoi automatique vers Geocaching.com${detail} — nouvelle tentative au prochain lancement ou à la prochaine ouverture de la cache.`,
    };
}

/** Résumé d'un sweep de retry (endpoint pending-pushes/retry) : messages pour
 * les envois réussis et pour les échecs persistants. Vide si rien à signaler. */
export function describeRetryOutcomes(outcomes: Array<{ gc_code?: string; ok?: boolean; dropped?: boolean; error?: string }>): AutoPushMessage[] {
    const succeeded = outcomes.filter(o => o.ok && !o.dropped && o.gc_code);
    const failed = outcomes.filter(o => !o.ok);
    const messages: AutoPushMessage[] = [];
    if (succeeded.length > 0) {
        const codes = succeeded.map(o => o.gc_code).join(', ');
        messages.push({
            kind: 'info',
            text: succeeded.length === 1
                ? `Coordonnées corrigées envoyées vers Geocaching.com (${codes})`
                : `Coordonnées corrigées envoyées vers Geocaching.com : ${codes}`,
        });
    }
    if (failed.length > 0) {
        messages.push({
            kind: 'warn',
            text: failed.length === 1
                ? `L'envoi des coordonnées de ${failed[0].gc_code ?? 'une cache'} vers Geocaching.com a encore échoué — nouvelle tentative au prochain lancement.`
                : `${failed.length} envois de coordonnées vers Geocaching.com ont encore échoué — nouvelle tentative au prochain lancement.`,
        });
    }
    return messages;
}
