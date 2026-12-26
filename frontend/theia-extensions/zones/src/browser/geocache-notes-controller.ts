import { inject, injectable } from '@theia/core/shared/inversify';
import { GcPersonalNoteAutoSyncMode, GeocacheDetailsPreferencesController } from './geocache-details-preferences-controller';
import { GeocacheNotesService } from './geocache-notes-service';
import { markdownToPlainText } from './log-markdown';
import {
    GeocacheNoteDto,
    GeocacheNoteType,
    HypothesisType,
    GlobalNotesResponse,
    GeocacheNotesApiResponse,
    GeocacheNotesHistoryResponse,
    RestoreNoteRevisionResponse,
    NotesImportReport,
    SyncFromGeocachingResponse,
    SyncNoteToGeocachingResponse
} from './geocache-notes-types';

export type GeocacheNoteSyncConflictDecision = 'append' | 'replace' | 'cancel';

export interface SyncUserNoteToGeocachingRequest {
    geocacheId: number;
    note: GeocacheNoteDto;
}

export interface SyncUserNoteToGeocachingResult {
    cancelled?: boolean;
    syncedFromGeocaching?: SyncFromGeocachingResponse;
    syncedToGeocaching?: SyncNoteToGeocachingResponse;
}

@injectable()
export class GeocacheNotesController {
    constructor(
        @inject(GeocacheNotesService) protected readonly notesService: GeocacheNotesService,
        @inject(GeocacheDetailsPreferencesController) protected readonly preferencesController: GeocacheDetailsPreferencesController
    ) {}

    getGcPersonalNoteAutoSyncMode(): GcPersonalNoteAutoSyncMode {
        return this.preferencesController.getGcPersonalNoteAutoSyncMode();
    }

    async listAllNotes(): Promise<GlobalNotesResponse> {
        return this.notesService.listAllNotes();
    }

    async loadNotes(geocacheId: number): Promise<GeocacheNotesApiResponse> {
        return this.notesService.getNotes(geocacheId);
    }

    async createNote(geocacheId: number, content: string, noteType: GeocacheNoteType): Promise<GeocacheNoteDto> {
        return this.notesService.createNote(geocacheId, {
            content,
            note_type: noteType,
            source: 'user'
        });
    }

    async updateNote(noteId: number, content: string, noteType: GeocacheNoteType, geocacheId?: number): Promise<GeocacheNoteDto> {
        return this.notesService.updateNote(noteId, {
            content,
            note_type: noteType
        }, geocacheId);
    }

    /** PUT limité au note_type (transition de statut d'hypothèse) : le contenu
     * Markdown n'est jamais renvoyé, le backend conserve le reste. */
    async setHypothesisStatus(noteId: number, note_type: HypothesisType, geocacheId?: number): Promise<GeocacheNoteDto> {
        return this.notesService.updateNote(noteId, { note_type }, geocacheId);
    }

    async deleteNote(noteId: number, geocacheId?: number): Promise<void> {
        await this.notesService.deleteNote(noteId, geocacheId);
    }

    async setNotePinned(geocacheId: number, noteId: number, pinned: boolean): Promise<GeocacheNoteDto> {
        return this.notesService.setNotePinned(geocacheId, noteId, pinned);
    }

    async exportNotes(geocacheId: number): Promise<Response> {
        return this.notesService.exportNotes(geocacheId);
    }

    async exportAllNotes(): Promise<Response> {
        return this.notesService.exportAllNotes();
    }

    async importNotes(payload: unknown): Promise<NotesImportReport> {
        return this.notesService.importNotes(payload);
    }

    async syncFromGeocaching(geocacheId: number, force: boolean = false): Promise<SyncFromGeocachingResponse> {
        return this.notesService.syncFromGeocaching(geocacheId, force);
    }

    async getNotesHistory(geocacheId: number): Promise<GeocacheNotesHistoryResponse> {
        return this.notesService.getNotesHistory(geocacheId);
    }

    async restoreNoteRevision(revisionId: number, geocacheId?: number): Promise<RestoreNoteRevisionResponse> {
        return this.notesService.restoreNoteRevision(revisionId, geocacheId);
    }

    async restoreGcNoteRevision(geocacheId: number, revisionId: number): Promise<SyncNoteToGeocachingResponse> {
        return this.notesService.restoreGcNoteRevision(geocacheId, revisionId);
    }

    async syncPersonalNoteToGeocaching(geocacheId: number, content: string): Promise<SyncNoteToGeocachingResponse> {
        // GC.com n'interprète pas le Markdown : tout ce qui part là-bas est
        // aplati en texte brut. Le contenu vient ici entièrement de l'éditeur
        // (édition directe), la conversion porte donc sur l'ensemble.
        return this.notesService.syncPersonalNoteToGeocaching(geocacheId, markdownToPlainText(content));
    }

    async syncUserNoteToGeocaching(
        request: SyncUserNoteToGeocachingRequest,
        resolveConflict: (existingGcNote: string, newText: string) => Promise<GeocacheNoteSyncConflictDecision>
    ): Promise<SyncUserNoteToGeocachingResult> {
        if (request.note.source !== 'user') {
            return { cancelled: true };
        }

        // La note du carnet est en Markdown, GC.com ne l'interprète pas :
        // le nouveau texte est aplati en texte brut AVANT le dialogue de
        // conflit, pour que ce qui est affiché (et concaténé) soit exactement
        // ce qui partira. La conversion ne porte que sur le nouveau texte —
        // jamais sur la note GC.com existante, dont les éventuels asterisques
        // littéraux (calculs, coordonnées) doivent être préservés tels quels.
        const newText = markdownToPlainText(request.note.content || '').trim();
        let finalContent = newText;

        // Import forcé avant chaque envoi, même si une note est connue
        // localement : le cache local peut être périmé (note modifiée sur
        // GC.com ou depuis l'appli mobile), et « Ajouter » concaténerait à
        // une version obsolète en écrasant les changements récents. Un échec
        // d'import interrompt l'envoi — mieux vaut ne rien pousser qu'écraser
        // à l'aveugle.
        const syncedFromGeocaching = await this.notesService.syncFromGeocaching(request.geocacheId, true);
        const existingGcNote = (syncedFromGeocaching.gc_personal_note || '').trim();

        if (existingGcNote.length > 0) {
            const decision = await resolveConflict(existingGcNote, newText);
            if (decision === 'cancel') {
                return { cancelled: true, syncedFromGeocaching };
            }

            if (decision === 'append') {
                finalContent = existingGcNote && newText
                    ? `${existingGcNote}\n\n${newText}`
                    : existingGcNote || newText;
            }
        }

        const syncedToGeocaching = await this.notesService.syncToGeocaching(
            request.note.id,
            request.geocacheId,
            finalContent
        );

        return {
            syncedFromGeocaching,
            syncedToGeocaching
        };
    }
}
