/**
 * Filtrage du carnet global — pur, sans dépendance UI, donc testable.
 *
 * Tout le filtrage est côté client : le backend renvoie la totalité des notes
 * (volumes modestes dans la pratique) et l'utilisateur raffine interactivement.
 */

import { GlobalNoteDto } from './geocache-notes-types';
import { Category, categoryOf } from './resolution-notes';

export type SolvedFilter = 'all' | 'not_solved' | 'in_progress' | 'solved';
export type HypothesisGlobalFilter = 'all' | 'hypothesis' | 'hypothesis_validated' | 'hypothesis_rejected';
export type GlobalSortOrder = 'updated_desc' | 'updated_asc' | 'cache_name';

export interface GlobalNotesFilter {
    category: Category | 'all';
    hypothesisStatus: HypothesisGlobalFilter;
    /** `undefined` = toutes zones. */
    zoneId?: number;
    solved: SolvedFilter;
    query: string;
    sort: GlobalSortOrder;
}

export const DEFAULT_GLOBAL_FILTER: GlobalNotesFilter = {
    category: 'all',
    hypothesisStatus: 'all',
    zoneId: undefined,
    solved: 'all',
    query: '',
    sort: 'updated_desc',
};

function normalize(value: string): string {
    return value
        .normalize('NFD')
        .replace(/[̀-ͯ]/g, '')
        .toLowerCase();
}

function matchesQuery(note: GlobalNoteDto, query: string): boolean {
    const trimmed = query.trim();
    if (!trimmed) {
        return true;
    }
    const needle = normalize(trimmed);
    return normalize(note.content).includes(needle)
        || normalize(note.geocache.name).includes(needle)
        || normalize(note.geocache.gc_code).includes(needle)
        || normalize(note.geocache.zone_name).includes(needle);
}

/** Applique le filtre complet et trie le résultat. */
export function filterGlobalNotes(notes: GlobalNoteDto[], filter: GlobalNotesFilter): GlobalNoteDto[] {
    const filtered = notes.filter(note => {
        if (filter.category !== 'all' && categoryOf(note) !== filter.category) {
            return false;
        }
        if (filter.category === 'hypothesis' && filter.hypothesisStatus !== 'all' && note.note_type !== filter.hypothesisStatus) {
            return false;
        }
        // Hors catégorie hypothèses, le sous-filtre d'état est sans objet —
        // mais s'il est actif et qu'on filtre quand même dessus, seules les
        // hypothèses de cet état peuvent matcher ; les autres catégories le
        // court-circuitent déjà.
        if (filter.zoneId !== undefined && note.geocache.zone_id !== filter.zoneId) {
            return false;
        }
        if (filter.solved !== 'all' && note.geocache.solved !== filter.solved) {
            return false;
        }
        return matchesQuery(note, filter.query);
    });

    const sorted = [...filtered];
    switch (filter.sort) {
        case 'updated_asc':
            sorted.sort((a, b) => (a.updated_at ?? '').localeCompare(b.updated_at ?? ''));
            break;
        case 'cache_name':
            sorted.sort((a, b) => {
                const byCache = a.geocache.name.localeCompare(b.geocache.name, 'fr');
                return byCache !== 0 ? byCache : (b.updated_at ?? '').localeCompare(a.updated_at ?? '');
            });
            break;
        default:
            sorted.sort((a, b) => (b.updated_at ?? '').localeCompare(a.updated_at ?? ''));
    }
    return sorted;
}

/** Zones présentes dans les notes, dédupliquées, triées par nom — pour le sélecteur. */
export function zonesOfNotes(notes: GlobalNoteDto[]): Array<{ id: number; name: string }> {
    const byId = new Map<number, string>();
    for (const note of notes) {
        byId.set(note.geocache.zone_id, note.geocache.zone_name);
    }
    return [...byId.entries()]
        .map(([id, name]) => ({ id, name }))
        .sort((a, b) => a.name.localeCompare(b.name, 'fr'));
}
