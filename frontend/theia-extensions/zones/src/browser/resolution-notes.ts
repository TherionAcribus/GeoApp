import { GeocacheNoteDto, GeocacheNoteType, HypothesisType } from './geocache-notes-types';

/** Catégories de filtrage du carnet : les trois statuts d'hypothèse sont regroupés. */
export type Category = 'user' | 'clue' | 'hypothesis' | 'calculation' | 'result' | 'system';

export interface NoteKind {
    label: string;
    icon: string;
}

const KINDS: Record<GeocacheNoteType, NoteKind> = {
    user: { label: 'Note libre', icon: 'codicon-edit' },
    system: { label: 'Système', icon: 'codicon-gear' },
    clue: { label: 'Indice', icon: 'codicon-lightbulb' },
    calculation: { label: 'Calcul', icon: 'codicon-symbol-operator' },
    result: { label: 'Résultat', icon: 'codicon-check' },
    hypothesis: { label: 'Hypothèse', icon: 'codicon-beaker' },
    hypothesis_validated: { label: 'Hypothèse', icon: 'codicon-pass' },
    hypothesis_rejected: { label: 'Hypothèse', icon: 'codicon-error' },
};

export const CATEGORIES: ReadonlyArray<{ id: Category; label: string }> = [
    { id: 'user', label: 'Notes libres' },
    { id: 'clue', label: 'Indices' },
    { id: 'hypothesis', label: 'Hypothèses' },
    { id: 'calculation', label: 'Calculs' },
    { id: 'result', label: 'Résultats' },
    { id: 'system', label: 'Système' },
];

/** Types proposés à la saisie/édition d'une note utilisateur. */
export const USER_CREATABLE_TYPES: ReadonlyArray<Exclude<GeocacheNoteType, 'system' | HypothesisType> | 'hypothesis'> = [
    'user', 'clue', 'hypothesis', 'calculation', 'result',
];

export const isHypothesisType = (noteType: string | undefined): noteType is HypothesisType =>
    noteType === 'hypothesis' || noteType === 'hypothesis_validated' || noteType === 'hypothesis_rejected';

export const categoryOf = (note: { note_type: string | undefined; source?: string; source_plugin?: string | null }): Category => {
    // EarthCoach est affiché et filtré avec les notes système.
    if (note.source === 'earthcoach' || note.source_plugin === 'earthcoach') {
        return 'system';
    }
    const t = note.note_type;
    if (isHypothesisType(t)) { return 'hypothesis'; }
    if (t === 'user' || t === 'clue' || t === 'calculation' || t === 'result' || t === 'system') { return t; }
    // Valeur historique inconnue : on range avec les notes libres plutôt que masquer.
    return 'user';
};

export const noteKind = (note: { note_type: string | undefined; source?: string; source_plugin?: string | null }): NoteKind => {
    if (note.source === 'earthcoach' || note.source_plugin === 'earthcoach') {
        return { label: 'EarthCoach', icon: 'codicon-sparkle' };
    }
    const kind = KINDS[note.note_type as GeocacheNoteType];
    if (kind) { return kind; }
    // Repli pour les valeurs historiques non reconnues : libellé brut, jamais vide.
    return { label: note.note_type || 'Note libre', icon: 'codicon-edit' };
};

export const noteLabel = (note: { note_type: string | undefined; source?: string; source_plugin?: string | null }): string =>
    noteKind(note).label;

export const statusLabel = (noteType: string | undefined): string => {
    switch (noteType) {
        case 'hypothesis_validated': return 'Validée';
        case 'hypothesis_rejected': return 'Écartée';
        default: return 'En cours';
    }
};

/** Recherche dans le carnet : insensible à la casse et aux accents. */
export const noteMatchesQuery = (note: GeocacheNoteDto, query: string): boolean => {
    const normalized = (v: string) => v.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
    const q = normalized(query.trim());
    if (!q) { return true; }
    return normalized(note.content).includes(q) || normalized(noteLabel(note)).includes(q);
};
