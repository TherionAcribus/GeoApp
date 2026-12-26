/** Limite de la note personnelle Geocaching.com (documentée par les clients
 * tiers) : au-delà, GC.com tronque ou rejette. Le backend refuse l'envoi. */
export const GC_PERSONAL_NOTE_MAX_CHARS = 2500;

export type HypothesisType = 'hypothesis' | 'hypothesis_validated' | 'hypothesis_rejected';
export type GeocacheNoteType = 'user' | 'system' | 'clue' | 'calculation' | 'result' | HypothesisType;

export interface GeocacheNoteDto {
    id: number;
    content: string;
    note_type: string;
    source: string;
    source_plugin?: string | null;
    created_at: string | null;
    updated_at: string | null;
    /** Épinglée pour la géocache courante — absent des réponses de
     * création/mise à jour (qui n'ont pas le contexte de la liaison). */
    pinned?: boolean;
}

/** Note du carnet global : le DTO enrichi du contexte de sa géocache. */
export interface GlobalNoteDto extends GeocacheNoteDto {
    geocache: {
        id: number;
        gc_code: string;
        name: string;
        solved: string;
        zone_id: number;
        zone_name: string;
    };
}

export interface GlobalNotesResponse {
    notes: GlobalNoteDto[];
}

export interface GeocacheNotesApiResponse {
    geocache_id: number;
    gc_code: string;
    name: string;
    gc_personal_note: string | null;
    gc_personal_note_synced_at: string | null;
    gc_personal_note_last_pushed_at: string | null;
    notes: GeocacheNoteDto[];
}

export interface SyncFromGeocachingResponse {
    geocache_id: number;
    gc_code: string;
    gc_personal_note: string | null;
    gc_personal_note_synced_at: string | null;
}

export interface SyncNoteToGeocachingResponse {
    geocache_id: number;
    gc_code: string;
    gc_personal_note: string | null;
    gc_personal_note_last_pushed_at: string | null;
}

export interface CreateGeocacheNoteInput {
    content: string;
    note_type: GeocacheNoteType;
    source?: string;
    source_plugin?: string | null;
}

export type UpdateGeocacheNoteInput =
    | { content: string; note_type?: GeocacheNoteType }
    | { content?: never; note_type: GeocacheNoteType };

/** Element d'historique restauration : version archivee de la note GC.com
 * ou snapshot d'une note du carnet avant modification/suppression. */
export interface GeocacheNoteHistoryItem {
    id: number;
    kind: 'gc_note' | 'note_edit' | 'note_delete';
    content: string;
    created_at: string | null;
    note_id?: number;
    note_exists?: boolean;
    note_type?: string;
    source?: string;
}

export interface GeocacheNotesHistoryResponse {
    geocache_id: number;
    items: GeocacheNoteHistoryItem[];
}

export interface RestoreNoteRevisionResponse {
    note: GeocacheNoteDto;
    restored: 'updated' | 'recreated';
}

/** Rapport d'import par lot (POST /api/notes/import). */
export interface NotesImportReport {
    imported_notes: number;
    skipped_duplicates: number;
    personal_notes_imported: number;
    personal_notes_skipped: number;
    unknown_caches: string[];
    errors: string[];
}
