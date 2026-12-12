/**
 * Historique local des dernières zones et fiches consultées, pour le tableau
 * de bord d'accueil. Module pur (pas de DI) : la persistance vit dans
 * localStorage, scopée par l'URL de base du backend (`base`), avec repli en
 * mémoire si le stockage est indisponible.
 */

export type RecentItem = {
    kind: 'zone' | 'cache';
    id: number;
    name: string;
    gcCode?: string;
    at: number;
};

const MAX_PER_KIND = 10;
const memoryFallback = new Map<string, RecentItem[]>();

function key(base: string): string {
    return `geoapp.recent.v1:${base.replace(/\/+$/, '')}`;
}

function isValidItem(value: unknown): value is RecentItem {
    if (typeof value !== 'object' || value === null) {
        return false;
    }
    const item = value as RecentItem;
    return (item.kind === 'zone' || item.kind === 'cache')
        && Number.isInteger(item.id) && item.id > 0
        && typeof item.name === 'string'
        && (item.gcCode === undefined || typeof item.gcCode === 'string')
        && typeof item.at === 'number' && item.at > 0 && item.at <= 8.64e15;
}

export function readHistory(base: string): RecentItem[] {
    // Le repli mémoire est prioritaire : il n'existe que si l'écriture dans
    // localStorage a échoué, auquel cas il est plus récent.
    const fallback = memoryFallback.get(key(base));
    if (fallback) {
        return fallback;
    }
    try {
        const raw = localStorage.getItem(key(base));
        if (!raw) {
            return [];
        }
        const parsed: unknown = JSON.parse(raw);
        return Array.isArray(parsed) ? parsed.filter(isValidItem) : [];
    } catch {
        return [];
    }
}

function writeHistory(base: string, items: RecentItem[]): void {
    try {
        localStorage.setItem(key(base), JSON.stringify(items));
        memoryFallback.delete(key(base));
    } catch {
        memoryFallback.set(key(base), items);
    }
}

function emitChanged(): void {
    try {
        window.dispatchEvent(new Event('geoapp-history-changed'));
    } catch {
        // Sans fenêtre (tests) : l'historique fonctionne quand même.
    }
}

/**
 * Enregistre une visite : la plus récente d'abord, dédupliquée par (kind, id),
 * 10 entrées max par kind. Le nom/code GC fourni remplace l'ancien quand il est
 * renseigné ; sinon on conserve celui déjà connu.
 */
export function recordVisit(base: string, item: Omit<RecentItem, 'at'>): void {
    if (!Number.isInteger(item.id) || item.id <= 0) {
        return;
    }
    const items = readHistory(base);
    const previous = items.find(existing => existing.kind === item.kind && existing.id === item.id);
    const entry: RecentItem = {
        kind: item.kind,
        id: item.id,
        name: item.name || previous?.name || '',
        gcCode: item.gcCode ?? previous?.gcCode,
        at: Date.now()
    };
    const rest = items.filter(existing => !(existing.kind === item.kind && existing.id === item.id));
    const next = [entry, ...rest];
    // Borne par kind, en gardant l'ordre « plus récent d'abord ».
    const counts = { zone: 0, cache: 0 };
    const bounded = next.filter(existing => ++counts[existing.kind] <= MAX_PER_KIND);
    writeHistory(base, bounded);
    emitChanged();
}

export function clearHistory(base: string): void {
    try {
        localStorage.removeItem(key(base));
        memoryFallback.delete(key(base));
    } catch {
        // Suppression impossible : le repli mémoire devient la source vide.
        memoryFallback.set(key(base), []);
    }
    emitChanged();
}

/**
 * Complète le nom/code GC d'une fiche déjà dans l'historique, sans changer sa
 * position ni son horodatage. No-op si la fiche n'y figure pas : un chargement
 * en arrière-plan ne réintroduit jamais une entrée effacée ou non visitée.
 */
export function updateVisitDetails(base: string, id: number, name: string, gcCode?: string): void {
    const items = readHistory(base);
    const index = items.findIndex(existing => existing.kind === 'cache' && existing.id === id);
    if (index === -1) {
        return;
    }
    const current = items[index];
    const next: RecentItem = {
        ...current,
        name: name || current.name,
        gcCode: gcCode ?? current.gcCode
    };
    if (next.name === current.name && next.gcCode === current.gcCode) {
        return;
    }
    const updated = [...items];
    updated[index] = next;
    writeHistory(base, updated);
    emitChanged();
}
