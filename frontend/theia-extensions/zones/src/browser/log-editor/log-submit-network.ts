/**
 * Envoi réseau d'un log de géocache vers le backend (POST /logs/submit).
 *
 * Extrait de `log-submit-service.ts` : aucune dépendance à Theia ni au DOM ici,
 * pour que la classification des erreurs — ce qui décide si un renvoi est sûr —
 * soit testable en Node. `log-submit-service.ts` ré-exporte tout ce module.
 */

import { TrackablePayloadEntry } from './trackables';
import { LogTypeValue } from './types';

/** URL de base du backend GeoApp. */
export type BackendBaseUrl = string;

/**
 * Payload d'envoi d'un log vers le backend — le contrat de `POST /logs/submit`.
 *
 * Définition unique : construit par `buildLogSubmissionPayload` (submission-orchestrator),
 * consommé ici. (Il y avait deux types identiques, `SubmitLogPayload` et
 * `LogSubmissionPayload`, qui pouvaient diverger silencieusement.)
 */
export interface LogSubmissionPayload {
    text: string;
    date: string;
    logType: LogTypeValue;
    favorite: boolean;
    images?: string[];
    trackables?: TrackablePayloadEntry[];
    /**
     * Identifie UN envoi aux yeux du backend : tant qu'il est en cours ou mémorisé,
     * un second POST avec le même identifiant attend le premier ou rejoue sa réponse
     * au lieu de poster un doublon. Commun aux deux essais de la retry automatique ;
     * un nouvel identifiant par clic sur « Envoyer » (cf. `newSubmitOperationId`).
     */
    operationId?: string;
}

/**
 * Identifiant d'opération pour un envoi de log, unique par géocache et par lot.
 *
 * Le préfixe du code GC rend l'identifiant lisible dans les journaux ; le suffixe
 * le distingue de tout autre envoi, y compris du prochain clic sur « Envoyer ».
 */
export function newSubmitOperationId(gcCode: string): string {
    const suffix = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID()
        : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    return `log-${gcCode}-${suffix}`;
}

/** Résultat structuré d'un envoi de log. */
export interface SubmitLogResult {
    ok: boolean;
    /** logReferenceCode renvoyé par Geocaching.com (en cas de succès). */
    logReferenceCode?: string;
    /** Vrai si le backend a détecté un log déjà existant (HTTP 409 + ALREADY_LOGGED). */
    alreadyLogged?: boolean;
    /** Date de trouvaille renvoyée par le backend dans le cas "already logged" (Found it uniquement). */
    foundDate?: string;
    /** Type de log que GC a déjà accepté, quand déjàLogged est vrai pour une note/DNF. */
    alreadyLoggedLogType?: LogTypeValue;
    /**
     * Vrai si le résultat distant est inconnu : timeouts réseau en vol ou
     * `UNKNOWN_REMOTE_OUTCOME` du backend — le log a pu être créé côté site.
     * Un tel résultat ne doit jamais être renvoyé à l'aveugle.
     */
    ambiguous?: boolean;
    /**
     * Vrai si le backend a refusé faute de session connectée (401 NOT_AUTHENTICATED) :
     * rien n'a été envoyé, mais toutes les caches suivantes échoueraient pareil —
     * l'appelant doit arrêter le lot et inviter à se reconnecter.
     */
    notAuthenticated?: boolean;
    /** Message d'erreur exploitable (en cas d'échec). */
    error?: string;
}

/** Délai avant un retry réseau (ms) : assez court pour ne pas bloquer l'utilisateur, assez long pour laisser le réseau revenir. */
export const SUBMIT_RETRY_DELAY_MS = 1_500;

/**
 * Délai avant timeout d'un envoi de log (ms). Il doit couvrir la durée réelle
 * côté backend — pré-contrôle de trouvaille (~5 s) puis POST vers Geocaching.com
 * (jusqu'à 60 s) — sinon le premier essai est abandonné alors que le backend
 * travaille encore, et son résultat n'arrive jamais jusqu'ici. En dessous de cette
 * durée, un log lent mais réussi serait systématiquement classé « incertain ».
 * Le dépassement résiduel (jeton CSRF renouvelé en vol, site très lent) reste
 * sûr : le retry porte le même `operationId` et rejoue la réponse du premier
 * essai au lieu de poster un doublon.
 */
const SUBMIT_TIMEOUT_MS = 75_000;

/**
 * Tente un envoi de log avec timeout.
 *
 * Retourne `{ retriable: true }` si l'erreur est réseau (timeout ou échec de connexion) :
 * le caller peut alors réessayer. Retourne `{ retriable: false, result }` si le backend
 * a répondu (même avec un code d'erreur) : la réponse est exploitable, pas de retry.
 */
async function submitOneLogWithTimeout(
    backendBaseUrl: BackendBaseUrl,
    geocacheId: number,
    payload: LogSubmissionPayload
): Promise<{ retriable: true } | { retriable: false; result: SubmitLogResult }> {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), SUBMIT_TIMEOUT_MS);
    try {
        const res = await fetch(`${backendBaseUrl}/api/geocaches/${geocacheId}/logs/submit`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            credentials: 'include',
            body: JSON.stringify(payload),
            signal: controller.signal,
        });

        let body: any = undefined;
        try {
            body = await res.json();
        } catch {
            body = undefined;
        }

        if (res.ok) {
            const ref = typeof body?.log_reference_code === 'string' ? body.log_reference_code : undefined;
            return { retriable: false, result: { ok: true, logReferenceCode: ref } };
        }

        const errorCode = typeof body?.error_code === 'string' ? body.error_code : undefined;

        // Session morte détectée avant tout envoi : rien n'est parti (échec ferme),
        // mais continuer le lot ne servirait à rien — l'appelant décide de l'arrêt.
        if (res.status === 401 || errorCode === 'NOT_AUTHENTICATED') {
            return {
                retriable: false,
                result: {
                    ok: false,
                    notAuthenticated: true,
                    error: "Session Geocaching.com expirée : reconnectez-vous, puis relancez l'envoi.",
                },
            };
        }

        if (res.status === 409 && errorCode === 'ALREADY_LOGGED') {
            // Le backend ne renvoie found_date que pour les "Found it". Pour les notes/DNF,
            // on transmet le type de log pour que le widget sache qu'il ne faut pas marquer
            // la cache comme "already_found".
            const foundDate = typeof body?.found_date === 'string' ? body.found_date : undefined;
            const alreadyLoggedLogType: LogTypeValue | undefined = foundDate
                ? 'found'
                : (payload.logType === 'dnf' ? 'dnf' : payload.logType === 'note' ? 'note' : undefined);
            return {
                retriable: false,
                result: { ok: false, alreadyLogged: true, foundDate, alreadyLoggedLogType },
            };
        }

        // Le backend a perdu la réponse de Geocaching.com après l'envoi : le log a
        // pu être créé. Ni l'appelant ni le retry automatique ne doivent le rejouer.
        if (errorCode === 'UNKNOWN_REMOTE_OUTCOME') {
            return {
                retriable: false,
                result: { ok: false, ambiguous: true, error: 'Résultat distant incertain : le log a peut-être été créé.' },
            };
        }

        // Le site a répondu mais sa réponse n'est pas reconnue (forme changée, 5xx…) :
        // le log a pu être créé — même prudence qu'une réponse perdue.
        if (errorCode === 'GC_UNRECOGNIZED_RESPONSE') {
            return {
                retriable: false,
                result: { ok: false, ambiguous: true, error: 'Réponse de Geocaching.com incomprise : le log a peut-être été créé.' },
            };
        }

        // Réponse incomprise ou coupure en vol, MAIS la relecture du logbook a
        // tranché : aucun log correspondant n'existe sur la cache. Échec ferme —
        // rien n'a été créé, le renvoi est sans risque (c'est la relecture qui
        // le prouve, pas la forme de la réponse).
        if (errorCode === 'GC_SUBMIT_FAILED') {
            return {
                retriable: false,
                result: {
                    ok: false,
                    error: 'Envoi non abouti, et le log n\'apparaît pas dans le logbook de la cache : rien n\'a été créé, le renvoi est sans risque.',
                },
            };
        }

        // L'envoi du premier essai n'a toujours pas fini côté backend après l'attente
        // (cas très lent, jeton CSRF renouvelé en vol…) : son issue reste inconnue.
        if (errorCode === 'OPERATION_IN_FLIGHT') {
            return {
                retriable: false,
                result: { ok: false, ambiguous: true, error: 'Envoi encore en cours côté serveur : le log a peut-être été créé.' },
            };
        }

        // Le backend n'a pas pu établir de connexion vers Geocaching.com : la
        // requête n'a jamais quitté le serveur, rien n'a été créé. Échec ferme —
        // ni ambiguous ni retry automatique (le premier essai est terminé, sa
        // réponse est mémorisée : un même operationId la rejouerait telle quelle).
        // Le renvoi par un nouveau clic, lui, est sans risque.
        if (errorCode === 'NETWORK_FAILED_BEFORE_RESPONSE') {
            return {
                retriable: false,
                result: { ok: false, error: 'Geocaching.com injoignable : rien n\'a été envoyé, le renvoi est sans risque.' },
            };
        }

        // Refus explicite du site : le motif (en anglais, celui de Geocaching.com)
        // est la seule information utile pour l'utilisateur — « did not return a
        // logReferenceCode » ne décrit que la mécanique interne.
        if (errorCode === 'GC_MISSING_LOG_REFERENCE') {
            const gcMessage = typeof body?.gc_error_message === 'string' && body.gc_error_message.trim()
                ? body.gc_error_message.trim()
                : undefined;
            return {
                retriable: false,
                result: {
                    ok: false,
                    error: gcMessage
                        ? `Refusé par Geocaching.com : ${gcMessage}`
                        : 'Refusé par Geocaching.com, sans motif précisé.',
                },
            };
        }

        // Validation du backend, avant tout envoi : échec ferme, rien n'est parti.
        // Le texte est borné à 4000 côté éditeur, mais un gabarit expansé peut
        // dépasser — l'utilisateur peut corriger et renvoyer sans risque.
        if (errorCode === 'TEXT_TOO_LONG') {
            return {
                retriable: false,
                result: { ok: false, error: 'Texte trop long : 4000 caractères maximum. Rien n\'a été envoyé, corrigez puis renvoyez.' },
            };
        }
        if (errorCode === 'INVALID_LOG_TYPE') {
            return {
                retriable: false,
                result: { ok: false, error: 'Type de log non pris en charge. Rien n\'a été envoyé.' },
            };
        }

        const detail = body?.error ? `: ${body.error}` : '';
        return { retriable: false, result: { ok: false, error: `Envoi refusé par le backend${detail}` } };
    } catch (e) {
        // TypeError = échec de connexion (réseau coupé, DNS, etc.)
        // AbortError = timeout
        // Dans les deux cas, le backend n'a pas répondu : on peut réessayer sans
        // risque de doublon — le retry porte le même `operationId`, donc même si le
        // premier essai est encore en vol ou a été accepté entre-temps, le backend
        // rejoue sa réponse au lieu de poster une seconde fois.
        const isAbort = e instanceof DOMException && e.name === 'AbortError';
        const isNetwork = e instanceof TypeError;
        if (isAbort || isNetwork) {
            console.warn('[log-submit-service] submitOneLog réseau/timéout, retry possible', e);
            return { retriable: true };
        }
        // Autre erreur inattendue : pas de retry
        console.error('[log-submit-service] submitOneLog error', e);
        return { retriable: false, result: { ok: false, error: 'Erreur réseau/backend' } };
    } finally {
        window.clearTimeout(timer);
    }
}

/** Soumet un log vers le backend, avec un retry automatique unique sur erreur réseau. */
export async function submitOneLog(
    backendBaseUrl: BackendBaseUrl,
    geocacheId: number,
    payload: LogSubmissionPayload
): Promise<SubmitLogResult> {
    const first = await submitOneLogWithTimeout(backendBaseUrl, geocacheId, payload);
    if (first.retriable === false) {
        return first.result;
    }

    // Retry unique après un court délai. Le cas vicieux (timeout alors que le backend
    // travaille encore) est sûr : le payload — donc l'`operationId` — est identique,
    // et le backend attend le premier essai ou rejoue sa réponse plutôt que de
    // poster un doublon.
    await new Promise(resolve => window.setTimeout(resolve, SUBMIT_RETRY_DELAY_MS));
    const retry = await submitOneLogWithTimeout(backendBaseUrl, geocacheId, payload);
    if (retry.retriable === false) {
        return retry.result;
    }

    // Deux échecs réseau consécutifs : on abandonne — et l'un des deux essais a pu
    // aboutir côté site sans que sa réponse revienne, le résultat est donc ambigu.
    return { ok: false, ambiguous: true, error: 'Erreur réseau (2 tentatives échouées)' };
}
