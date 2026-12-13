import type { GeocacheLogDto } from './geocache-logs-types';

/**
 * Journal de la géocache : regroupements, filtres et faits calculés sur la
 * liste des logs **chargés** — jamais de score global ni d'extrapolation
 * aux logs non récupérés.
 */

export type JournalFilter = 'all' | 'found' | 'dnf' | 'note' | 'maintenance' | 'owner' | 'photos';

export type LogKind = 'found' | 'dnf' | 'note' | 'maintenance' | 'other';

const normalizeType = (t: string): string =>
    t.trim().toLowerCase().replace(/[’‘]/g, '\'');

const FOUND_TYPES = new Set(['found', 'found it', 'attended', 'webcam', 'webcam photo taken']);
const DNF_TYPES = new Set(['dnf', 'did not find', "didn't find it", 'did not find it', 'not found']);
const NOTE_TYPES = new Set(['note', 'write note']);
const MAINTENANCE_TYPES = new Set([
    'needs maintenance', 'owner maintenance', 'maintenance', 'needs archived'
]);

/** Famille d'un type de log — même vocabulaire que le backend (FIND_LOG_TYPES). */
export function logKind(type: string): LogKind {
    const t = normalizeType(type);
    if (FOUND_TYPES.has(t)) { return 'found'; }
    if (DNF_TYPES.has(t)) { return 'dnf'; }
    if (NOTE_TYPES.has(t)) { return 'note'; }
    if (MAINTENANCE_TYPES.has(t)) { return 'maintenance'; }
    return 'other';
}

const TYPE_LABELS: Record<string, string> = {
    'found': 'Trouvée',
    'found it': 'Trouvée',
    'attended': 'Présent',
    'webcam': 'Webcam',
    'webcam photo taken': 'Photo webcam',
    'dnf': 'DNF',
    'did not find': 'Pas trouvée',
    "didn't find it": 'Pas trouvée',
    'did not find it': 'Pas trouvée',
    'not found': 'Pas trouvée',
    'note': 'Note',
    'write note': 'Note',
    'needs maintenance': 'Entretien demandé',
    'owner maintenance': 'Entretien du propriétaire',
    'maintenance': 'Entretien',
    'needs archived': 'Archivage demandé',
    'temporarily disabled': 'Désactivée',
    'archived': 'Archivée',
    'enabled': 'Réactivée',
    'will attend': 'Sera présent'
};

/** Libellé français du type de log ; l'original s'il n'est pas connu. */
export function logTypeLabel(type: string): string {
    return TYPE_LABELS[normalizeType(type)] ?? type;
}

/** Demande d'entretien d'un visiteur — « Needs Archived » est un autre fait. */
export function isMaintenanceRequest(log: GeocacheLogDto): boolean {
    return normalizeType(log.log_type) === 'needs maintenance';
}

/** Demande d'archivage : signal plus fort qu'un entretien, affiché à part. */
export function isArchiveRequest(log: GeocacheLogDto): boolean {
    return normalizeType(log.log_type) === 'needs archived';
}

export function isOwnerMaintenance(log: GeocacheLogDto): boolean {
    const t = normalizeType(log.log_type);
    return t === 'owner maintenance' || t === 'maintenance';
}

const casefold = (s: string): string => s.trim().toLowerCase();

/** Vrai si le log est signé par le propriétaire de la cache.
 * Le GUID tranche quand les deux côtés le connaissent ; sinon, nom non vide
 * égal à la casse près (les accents comptent dans une identité). */
export function isOwnerLog(
    log: GeocacheLogDto,
    owner?: string | null,
    ownerGuid?: string | null
): boolean {
    if (ownerGuid && log.author_guid) {
        return log.author_guid.trim().toLowerCase() === ownerGuid.trim().toLowerCase();
    }
    if (owner && log.author) {
        return casefold(log.author) === casefold(owner);
    }
    return false;
}

/** Sous-chaîne insensible aux accents et à la casse (NFD + diacritiques). */
const fold = (s: string): string =>
    s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

export function matchesJournal(
    log: GeocacheLogDto,
    filter: JournalFilter,
    query: string,
    owner?: string | null,
    ownerGuid?: string | null
): boolean {
    switch (filter) {
        case 'found': if (logKind(log.log_type) !== 'found') { return false; } break;
        case 'dnf': if (logKind(log.log_type) !== 'dnf') { return false; } break;
        case 'note': if (logKind(log.log_type) !== 'note') { return false; } break;
        case 'maintenance': if (logKind(log.log_type) !== 'maintenance') { return false; } break;
        case 'owner': if (!isOwnerLog(log, owner, ownerGuid)) { return false; } break;
        case 'photos': if (!(log.images ?? []).length) { return false; } break;
        case 'all': break;
    }
    const q = fold(query.trim());
    if (!q) {
        return true;
    }
    const haystack = [
        log.author,
        log.text,
        log.log_type,
        logTypeLabel(log.log_type),
        ...(log.images ?? []).map(i => `${i.title ?? ''} ${i.description ?? ''}`)
    ].filter(Boolean).join(' ');
    return fold(haystack).includes(q);
}

export interface JournalSummary {
    loadedCount: number;
    foundCount: number;
    dnfCount: number;
    noteCount: number;
    maintenanceCount: number;
    ownerCount: number;
    photosCount: number;
    /** Date du log le plus récent de chaque famille, ou 'Date inconnue'. */
    latestFound?: string;
    latestDnf?: string;
    /** Dernière demande d'entretien (visiteur) et dernier entretien du
     * propriétaire — deux événements distincts, sans résolution inférée. */
    latestMaintenanceRequest?: string;
    latestOwnerMaintenance?: string;
    /** Dernière demande d'archivage, factuelle et séparée de l'entretien. */
    latestArchiveRequest?: string;
    /** DNF consécutifs en tête, notes et autres ignorés : « tentatives ». */
    consecutiveDnf: number;
    /** Amis distincts qui ont un log de trouvaille chargé. */
    friendFinders: number;
    friendLogs: number;
}

/** Faits calculés sur `logs`, attendus du plus récent au plus ancien. */
export function journalSummary(
    logs: GeocacheLogDto[],
    owner?: string | null,
    ownerGuid?: string | null
): JournalSummary {
    const s: JournalSummary = {
        loadedCount: logs.length,
        foundCount: 0, dnfCount: 0, noteCount: 0,
        maintenanceCount: 0, ownerCount: 0, photosCount: 0,
        consecutiveDnf: 0, friendFinders: 0, friendLogs: 0
    };
    const finders = new Set<string>();
    let attemptsEnded = false;
    for (const log of logs) {
        const kind = logKind(log.log_type);
        const date = log.date ?? 'Date inconnue';
        if (kind === 'found') {
            s.foundCount++;
            s.latestFound ??= date;
            attemptsEnded = true;
            if (log.is_friend_log) {
                // Le nom d'abord (comparable au comptage distinct côté serveur),
                // le GUID en repli pour les auteurs sans nom exploitable.
                const key = log.author?.trim().toLowerCase() || log.author_guid?.trim().toLowerCase() || '';
                if (key) { finders.add(key); }
            }
        } else if (kind === 'dnf') {
            s.dnfCount++;
            s.latestDnf ??= date;
            if (!attemptsEnded) { s.consecutiveDnf++; }
        } else if (kind === 'note') {
            s.noteCount++;
        } else {
            // 'other' : ni tentative ni note — n'interrompt pas la série.
            if (kind === 'maintenance') {
                s.maintenanceCount++;
            }
        }
        if (kind === 'maintenance') {
            if (isArchiveRequest(log)) {
                s.latestArchiveRequest ??= date;
            } else if (isMaintenanceRequest(log)) {
                s.latestMaintenanceRequest ??= date;
            } else if (isOwnerMaintenance(log)) {
                s.latestOwnerMaintenance ??= date;
            }
        }
        if (owner?.trim() || ownerGuid?.trim()) {
            if (isOwnerLog(log, owner?.trim() || undefined, ownerGuid?.trim() || undefined)) { s.ownerCount++; }
        }
        if ((log.images ?? []).length > 0) { s.photosCount++; }
        if (log.is_friend_log) { s.friendLogs++; }
    }
    s.friendFinders = finders.size;
    return s;
}
