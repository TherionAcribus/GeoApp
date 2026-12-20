/**
 * Service de soumission des logs vers Geocaching.com (via le backend).
 *
 * Extrait de `geocache-log-editor-widget.tsx` (découpage phase 3). Fonctions pures :
 * les appels HTTP et la construction du récapitulatif sont ici, l'orchestration
 * de l'état (boucle de soumission, statuts par cache, progression) reste dans le widget.
 */

import { ConfirmDialog } from '@theia/core/lib/browser';
import { dayOffsetFromToday, formatIsoDateFr, getLogTypeLabel, todayIsoDate } from './helpers';
import { TrackablePayloadEntry } from './trackables';
import { GeocacheListItem, LogTypeValue, SelectedLogImage } from './types';

/** URL de base du backend GeoApp. */
export type BackendBaseUrl = string;

/** Payload d'envoi d'un log vers le backend. */
export interface SubmitLogPayload {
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
    /** Message d'erreur exploitable (en cas d'échec). */
    error?: string;
}

/** Dimension maximale (px) du grand côté d'une photo envoyée : au-delà, on réduit côté client. */
const IMAGE_MAX_DIMENSION_PX = 1600;

/** Qualité JPEG de ré-encodage des photos réduites. */
const IMAGE_JPEG_QUALITY = 0.85;

/** En dessous de cette taille, ré-encoder ne vaut pas le coût de décodage : on envoie tel quel. */
const IMAGE_COMPRESS_MIN_BYTES = 1 * 1024 * 1024;

/** Marge sous la limite backend (10 Mio) : au-delà on ré-encode même un JPEG déjà aux bonnes dimensions. */
const IMAGE_MAX_SAFE_BYTES = 9 * 1024 * 1024;

/** Délai avant timeout d'un upload de photo (ms) : payload binaire, plus long qu'un envoi de log. */
const IMAGE_UPLOAD_TIMEOUT_MS = 60_000;

/** Délai avant un retry réseau (ms) : assez court pour ne pas bloquer l'utilisateur, assez long pour laisser le réseau revenir. */
const SUBMIT_RETRY_DELAY_MS = 1_500;

/**
 * Réduit une photo avant envoi : borne le grand côté à IMAGE_MAX_DIMENSION_PX et
 * ré-encode en JPEG. Les photos de smartphone dépassent régulièrement la limite
 * backend de 10 Mio (413) et plombent l'upload sur réseau lent.
 *
 * En cas d'échec de décodage, ou si le résultat n'est pas plus petit que l'original,
 * on renvoie le fichier d'origine : la compression ne doit jamais bloquer l'envoi.
 */
async function compressImageForUpload(file: File): Promise<File> {
    if (file.size <= IMAGE_COMPRESS_MIN_BYTES) {
        return file;
    }
    try {
        // 'from-image' (défaut de la spec) manque dans le type ImageOrientation de TS 4.9 : cast nécessaire.
        const bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' as ImageOrientation });
        try {
            const scale = Math.min(1, IMAGE_MAX_DIMENSION_PX / Math.max(bitmap.width, bitmap.height));
            if (scale >= 1 && file.type === 'image/jpeg' && file.size <= IMAGE_MAX_SAFE_BYTES) {
                return file;
            }
            const width = Math.max(1, Math.round(bitmap.width * scale));
            const height = Math.max(1, Math.round(bitmap.height * scale));
            const canvas = document.createElement('canvas');
            canvas.width = width;
            canvas.height = height;
            const ctx = canvas.getContext('2d');
            if (!ctx) {
                return file;
            }
            // JPEG n'a pas de canal alpha : fond blanc pour les PNG/WebP transparents.
            ctx.fillStyle = '#ffffff';
            ctx.fillRect(0, 0, width, height);
            ctx.drawImage(bitmap, 0, 0, width, height);
            const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/jpeg', IMAGE_JPEG_QUALITY));
            if (!blob || blob.size >= file.size) {
                return file;
            }
            const name = `${file.name.replace(/\.[^.]+$/, '')}.jpg`;
            return new File([blob], name, { type: 'image/jpeg', lastModified: file.lastModified });
        } finally {
            bitmap.close();
        }
    } catch (e) {
        console.warn('[log-submit-service] compression image impossible, envoi du fichier original', e);
        return file;
    }
}

/**
 * Tente un upload de photo avec timeout.
 *
 * Même convention que `submitOneLogWithTimeout` : `{ retriable: true }` quand le backend
 * n'a pas répondu (réseau coupé ou timeout). Le retry peut créer une photo orpheline
 * côté Geocaching.com si le premier envoi avait en fait abouti — sans conséquence,
 * seul le GUID retourné est rattaché au log.
 */
async function uploadOneLogImageWithTimeout(
    backendBaseUrl: BackendBaseUrl,
    geocacheId: number,
    file: File
): Promise<{ retriable: true } | { retriable: false; result: Pick<SelectedLogImage, 'status' | 'imageGuid' | 'error'> }> {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), IMAGE_UPLOAD_TIMEOUT_MS);
    try {
        const form = new FormData();
        form.append('image_file', file, file.name);

        const res = await fetch(`${backendBaseUrl}/api/geocaches/${geocacheId}/logs/images/upload`, {
            method: 'POST',
            credentials: 'include',
            body: form,
            signal: controller.signal,
        });

        let body: any = undefined;
        try {
            body = await res.json();
        } catch {
            body = undefined;
        }

        if (!res.ok) {
            const detail = body?.error ? `: ${body.error}` : '';
            return { retriable: false, result: { status: 'failed', error: `HTTP ${res.status}${detail}` } };
        }

        const guid = typeof body?.image_guid === 'string' ? body.image_guid : undefined;
        if (!guid) {
            return { retriable: false, result: { status: 'failed', error: 'Missing image_guid' } };
        }

        return { retriable: false, result: { status: 'ok', imageGuid: guid, error: undefined } };
    } catch (e) {
        // TypeError = échec de connexion (réseau coupé, DNS, etc.)
        // AbortError = timeout
        const isAbort = e instanceof DOMException && e.name === 'AbortError';
        const isNetwork = e instanceof TypeError;
        if (isAbort || isNetwork) {
            console.warn('[log-submit-service] upload image réseau/timéout, retry possible', e);
            return { retriable: true };
        }
        console.error('[log-submit-service] uploadOneLogImage error', e);
        return { retriable: false, result: { status: 'failed', error: 'Erreur réseau/backend' } };
    } finally {
        window.clearTimeout(timer);
    }
}

/** Upload une seule image vers le backend : compression côté client, timeout et un retry réseau. */
export async function uploadOneLogImage(
    backendBaseUrl: BackendBaseUrl,
    geocacheId: number,
    img: SelectedLogImage
): Promise<SelectedLogImage> {
    const file = await compressImageForUpload(img.file);

    const first = await uploadOneLogImageWithTimeout(backendBaseUrl, geocacheId, file);
    if (first.retriable === false) {
        return { ...img, ...first.result };
    }

    // Retry unique après un court délai, comme pour l'envoi de log.
    await new Promise(resolve => window.setTimeout(resolve, SUBMIT_RETRY_DELAY_MS));
    const retry = await uploadOneLogImageWithTimeout(backendBaseUrl, geocacheId, file);
    if (retry.retriable === false) {
        return { ...img, ...retry.result };
    }

    // Deux échecs réseau consécutifs : on abandonne.
    return { ...img, status: 'failed', error: 'Erreur réseau (2 tentatives échouées)' };
}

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
    payload: SubmitLogPayload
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

        // L'envoi du premier essai n'a toujours pas fini côté backend après l'attente
        // (cas très lent, jeton CSRF renouvelé en vol…) : son issue reste inconnue.
        if (errorCode === 'OPERATION_IN_FLIGHT') {
            return {
                retriable: false,
                result: { ok: false, ambiguous: true, error: 'Envoi encore en cours côté serveur : le log a peut-être été créé.' },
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
    payload: SubmitLogPayload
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

/** Libellé affichable d'un type de log (ré-exporté depuis helpers pour compat). */
export { getLogTypeLabel };

/** Formate une date `YYYY-MM-DD` en ISO avec heure fixe pour l'API field notes. */
export function formatVisitedIso(dateOnly: string): string {
    const safe = (dateOnly || '').trim();
    if (!/^\d{4}-\d{2}-\d{2}$/.test(safe)) {
        return `${todayIsoDate()}T12:00Z`;
    }
    return `${safe}T12:00Z`;
}

/** Échappe le texte d'une field note (format CSV GSAK). */
export function escapeFieldNotesText(value: string): string {
    return (value || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n').replace(/"/g, '""');
}

/** Contexte nécessaire à la construction du récapitulatif avant envoi. */
export interface SubmissionSummaryContext {
    logDate: string;
    useSameTextForAll: boolean;
    geocaches: GeocacheListItem[];
    perCacheFavorite: Record<number, boolean>;
    globalImagesCount: number;
    /** Type de log effectif d'une géocache (sanitizé). */
    getLogTypeForGeocacheId: (geocacheId: number) => LogTypeValue;
    /** Nombre d'images pour une géocache. */
    getImagesForGeocacheId: (geocacheId: number) => number;
    /** Vrai si la géocache est marquée "Ne pas loguer". */
    isGeocacheSkipped: (geocacheId: number) => boolean;
    /** Vrai si le log a déjà été envoyé avec succès. */
    isGeocacheSubmittedOk: (geocacheId: number) => boolean;
    /** Vrai si le résultat du dernier envoi est incertain : jamais renvoyée à l'aveugle. */
    isGeocacheUncertain?: (geocacheId: number) => boolean;
    /** Lignes sur les trackables (visites, dépôts), cf. `buildTrackableSummaryLines`. */
    trackableLines?: { text: string; highlight: boolean }[];
    /** Signalements (NM / NA) à envoyer, cf. `describePendingProblems`. */
    problemLine?: string;
}

/** Construit le nœud DOM du récapitulatif avant envoi. */
export function buildSubmissionSummaryNode(
    toSubmit: GeocacheListItem[],
    ctx: SubmissionSummaryContext
): HTMLElement {
    const node = document.createElement('div');
    node.style.textAlign = 'left';
    node.style.lineHeight = '1.5';

    const intro = document.createElement('div');
    intro.style.marginBottom = '8px';
    intro.textContent = toSubmit.length === 0
        ? 'Aucun log de trouvaille, de non-trouvaille ou de note ne part, seulement :'
        : toSubmit.length === 1
            ? '1 log va être publié sur Geocaching.com :'
            : `${toSubmit.length} logs vont être publiés sur Geocaching.com :`;
    node.appendChild(intro);

    const list = document.createElement('ul');
    list.style.margin = '0';
    list.style.paddingLeft = '18px';
    node.appendChild(list);

    const addLine = (text: string, highlight = false): void => {
        const item = document.createElement('li');
        item.textContent = text;
        if (highlight) {
            item.style.color = 'var(--theia-editorWarning-foreground, var(--theia-errorForeground))';
            item.style.fontWeight = '600';
        }
        list.appendChild(item);
    };

    const counts: Record<'found' | 'dnf' | 'note', number> = { found: 0, dnf: 0, note: 0 };
    for (const gc of toSubmit) {
        const logTypeForGc = ctx.getLogTypeForGeocacheId(gc.id);
        if (logTypeForGc !== 'skip') {
            counts[logTypeForGc] += 1;
        }
    }
    if (counts.found > 0) {
        addLine(`✅ ${counts.found} × Found it`);
    }
    if (counts.dnf > 0) {
        addLine(`❌ ${counts.dnf} × Didn't find it`);
    }
    if (counts.note > 0) {
        addLine(`📝 ${counts.note} × Write note`);
    }

    const offset = dayOffsetFromToday(ctx.logDate);
    let dateSuffix = '';
    if (offset === 0) {
        dateSuffix = " (aujourd'hui)";
    } else if (offset === -1) {
        dateSuffix = ' (hier)';
    } else if (offset !== undefined && offset < 0) {
        dateSuffix = ` (il y a ${-offset} jours)`;
    } else if (offset !== undefined && offset > 0) {
        dateSuffix = offset === 1 ? ' (demain !)' : ` (dans ${offset} jours !)`;
    }
    addLine(`📅 Date de visite : ${formatIsoDateFr(ctx.logDate)}${dateSuffix}`, offset !== undefined && offset > 0);

    const favorites = toSubmit.filter(gc => ctx.getLogTypeForGeocacheId(gc.id) === 'found' && ctx.perCacheFavorite[gc.id] === true).length;
    if (favorites > 0) {
        addLine(`⭐ ${favorites} point(s) favori(s) donné(s)`);
    }

    const photoCount = toSubmit.reduce((total, gc) => total + ctx.getImagesForGeocacheId(gc.id), 0);
    if (photoCount > 0) {
        addLine(ctx.useSameTextForAll
            ? `🖼️ ${ctx.globalImagesCount} photo(s) sur chacun des logs`
            : `🖼️ ${photoCount} photo(s) au total`);
    }

    const skipped = ctx.geocaches.filter(gc => ctx.isGeocacheSkipped(gc.id));
    if (skipped.length > 0) {
        const codes = skipped.slice(0, 6).map(gc => gc.gc_code).join(', ');
        const more = skipped.length > 6 ? `, +${skipped.length - 6}` : '';
        addLine(`⏭️ ${skipped.length} géocache(s) en « Ne pas loguer », non envoyée(s) : ${codes}${more}`);
    }

    const uncertain = ctx.isGeocacheUncertain
        ? ctx.geocaches.filter(gc => ctx.isGeocacheUncertain!(gc.id) && !ctx.isGeocacheSkipped(gc.id))
        : [];
    if (uncertain.length > 0) {
        const codes = uncertain.slice(0, 6).map(gc => gc.gc_code).join(', ');
        const more = uncertain.length > 6 ? `, +${uncertain.length - 6}` : '';
        addLine(`❓ ${uncertain.length} géocache(s) au résultat incertain, non renvoyée(s) : ${codes}${more} — à vérifier sur Geocaching.com`, true);
    }

    for (const line of ctx.trackableLines ?? []) {
        addLine(line.text, line.highlight);
    }

    if (ctx.problemLine) {
        addLine(ctx.problemLine, true);
    }

    const alreadySent = ctx.geocaches.filter(gc => ctx.isGeocacheSubmittedOk(gc.id)).length;
    if (alreadySent > 0) {
        addLine(`✔️ ${alreadySent} log(s) déjà envoyé(s) plus tôt, non renvoyé(s)`);
    }

    const footer = document.createElement('div');
    footer.style.marginTop = '10px';
    footer.style.opacity = '0.75';
    footer.textContent = "Un log publié ne peut plus être modifié ni supprimé depuis l'application.";
    node.appendChild(footer);

    return node;
}

/** Ouvre la boîte de dialogue de confirmation d'envoi. */
export async function confirmSubmission(
    toSubmit: GeocacheListItem[],
    ctx: SubmissionSummaryContext
): Promise<boolean> {
    const dialog = new ConfirmDialog({
        title: 'Envoyer sur Geocaching.com ?',
        msg: buildSubmissionSummaryNode(toSubmit, ctx),
        ok: toSubmit.length === 0
            ? 'Envoyer les signalements'
            : toSubmit.length === 1 ? 'Envoyer le log' : `Envoyer les ${toSubmit.length} logs`,
        cancel: 'Annuler',
        maxWidth: 520,
    });
    return (await dialog.open()) === true;
}

/** Construit le contenu d'une field note (format CSV GSAK). */
export function buildFieldNotes(
    geocaches: GeocacheListItem[],
    logDate: string,
    useSameTextForAll: boolean,
    globalText: string,
    perCacheText: Record<number, string>,
    getLogTypeForGeocacheId: (geocacheId: number) => LogTypeValue,
    isGeocacheSkipped: (geocacheId: number) => boolean
): string {
    const visited = formatVisitedIso(logDate);

    // "Ne pas loguer" n'existe pas dans le format field notes : ces géocaches sont simplement absentes.
    const lines = geocaches
        .filter(gc => !isGeocacheSkipped(gc.id))
        .map(gc => {
            const rawText = useSameTextForAll ? globalText : (perCacheText[gc.id] ?? '');
            const escaped = escapeFieldNotesText(rawText);
            return `${gc.gc_code},${visited},${getLogTypeLabel(getLogTypeForGeocacheId(gc.id))},"${escaped}"`;
        });

    return lines.join('\n');
}
