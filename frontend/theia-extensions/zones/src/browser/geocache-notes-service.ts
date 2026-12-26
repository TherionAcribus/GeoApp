import { inject, injectable } from '@theia/core/shared/inversify';
import { BackendApiClient } from './backend-api-client';
import {
    CreateGeocacheNoteInput,
    GeocacheNoteDto,
    GeocacheNotesApiResponse,
    GeocacheNotesHistoryResponse,
    GlobalNotesResponse,
    RestoreNoteRevisionResponse,
    NotesImportReport,
    SyncFromGeocachingResponse,
    SyncNoteToGeocachingResponse,
    UpdateGeocacheNoteInput
} from './geocache-notes-types';

@injectable()
export class GeocacheNotesService {
    constructor(
        @inject(BackendApiClient) protected readonly apiClient: BackendApiClient
    ) {}

    get onNotesUpdatedEventName(): string {
        return 'geoapp-geocache-notes-updated';
    }

    /** Signale aux widgets interesses (dossier EarthCoach, panneau notes) que
     * les notes de cette geocache ont change, quel que soit l'appelant. */
    protected emitNotesUpdated(geocacheId: number | undefined): void {
        if (typeof window === 'undefined' || !geocacheId) {
            return;
        }
        window.dispatchEvent(new CustomEvent(this.onNotesUpdatedEventName, { detail: { geocacheId } }));
    }

    async listAllNotes(): Promise<GlobalNotesResponse> {
        return this.apiClient.requestJson<GlobalNotesResponse>(
            '/api/notes',
            {},
            'Erreur lors du chargement du carnet global'
        );
    }

    async getNotes(geocacheId: number): Promise<GeocacheNotesApiResponse> {
        return this.apiClient.requestJson<GeocacheNotesApiResponse>(
            `/api/geocaches/${geocacheId}/notes`,
            {},
            'Erreur lors du chargement des notes'
        );
    }

    async createNote(geocacheId: number, payload: CreateGeocacheNoteInput): Promise<GeocacheNoteDto> {
        const response = await this.apiClient.requestJson<{ note: GeocacheNoteDto }>(
            `/api/geocaches/${geocacheId}/notes`,
            this.apiClient.createJsonInit('POST', payload),
            'Erreur lors de la creation de la note'
        );
        this.emitNotesUpdated(geocacheId);
        return response.note;
    }

    async updateNote(noteId: number, payload: UpdateGeocacheNoteInput, geocacheId?: number): Promise<GeocacheNoteDto> {
        const response = await this.apiClient.requestJson<{ note: GeocacheNoteDto }>(
            `/api/notes/${noteId}`,
            this.apiClient.createJsonInit('PUT', payload),
            'Erreur lors de la mise à jour de la note'
        );
        // Le DTO ne porte pas geocache_id: les appelants le connaissent tous.
        this.emitNotesUpdated(geocacheId);
        return response.note;
    }

    async deleteNote(noteId: number, geocacheId?: number): Promise<void> {
        await this.apiClient.requestVoid(
            `/api/notes/${noteId}`,
            { method: 'DELETE' },
            'Erreur lors de la suppression de la note'
        );
        this.emitNotesUpdated(geocacheId);
    }

    async setNotePinned(geocacheId: number, noteId: number, pinned: boolean): Promise<GeocacheNoteDto> {
        const response = await this.apiClient.requestJson<{ note: GeocacheNoteDto }>(
            `/api/geocaches/${geocacheId}/notes/${noteId}/pin`,
            this.apiClient.createJsonInit('PUT', { pinned }),
            'Erreur lors de l\'épinglage de la note'
        );
        this.emitNotesUpdated(geocacheId);
        return response.note;
    }

    /** Export JSON du carnet de la cache — réponse brute pour le téléchargement. */
    async exportNotes(geocacheId: number): Promise<Response> {
        return this.apiClient.requestResponse(
            `/api/geocaches/${geocacheId}/notes/export`,
            {},
            'Erreur lors de l\'export du carnet'
        );
    }

    /** Export JSON global (toutes les caches) — réponse brute pour le téléchargement. */
    async exportAllNotes(): Promise<Response> {
        return this.apiClient.requestResponse(
            '/api/notes/export',
            {},
            'Erreur lors de l\'export du carnet global'
        );
    }

    /** Import par lot au format geoapp-carnet-export. */
    async importNotes(payload: unknown): Promise<NotesImportReport> {
        return this.apiClient.requestJson<NotesImportReport>(
            '/api/notes/import',
            this.apiClient.createJsonInit('POST', payload),
            'Erreur lors de l\'import du carnet'
        );
    }

    async syncFromGeocaching(geocacheId: number, force: boolean = false): Promise<SyncFromGeocachingResponse> {
        const query = force ? '?force=true' : '';
        const response = await this.apiClient.requestJson<SyncFromGeocachingResponse>(
            `/api/geocaches/${geocacheId}/notes/sync-from-geocaching${query}`,
            { method: 'POST' },
            'Erreur lors de la synchronisation des notes Geocaching.com'
        );
        // La synchro peut creer ou re-ecrire des notes cote backend.
        this.emitNotesUpdated(geocacheId);
        return response;
    }

    async syncToGeocaching(
        noteId: number,
        geocacheId: number,
        content: string
    ): Promise<SyncNoteToGeocachingResponse> {
        return this.apiClient.requestJson<SyncNoteToGeocachingResponse>(
            `/api/notes/${noteId}/sync-to-geocaching?geocacheId=${geocacheId}`,
            this.apiClient.createJsonInit('POST', { content }),
            'Erreur lors de l\'envoi de la note vers Geocaching.com'
        );
    }

    async syncPersonalNoteToGeocaching(geocacheId: number, content: string): Promise<SyncNoteToGeocachingResponse> {
        return this.apiClient.requestJson<SyncNoteToGeocachingResponse>(
            `/api/geocaches/${geocacheId}/notes/sync-to-geocaching`,
            this.apiClient.createJsonInit('POST', { content }),
            'Erreur lors de l\'envoi de la note vers Geocaching.com'
        );
    }

    async getNotesHistory(geocacheId: number): Promise<GeocacheNotesHistoryResponse> {
        return this.apiClient.requestJson<GeocacheNotesHistoryResponse>(
            `/api/geocaches/${geocacheId}/notes/history`,
            {},
            'Erreur lors du chargement de l\'historique des notes'
        );
    }

    async restoreNoteRevision(revisionId: number, geocacheId?: number): Promise<RestoreNoteRevisionResponse> {
        const response = await this.apiClient.requestJson<RestoreNoteRevisionResponse>(
            `/api/notes/revisions/${revisionId}/restore`,
            this.apiClient.createJsonInit('POST', {}),
            'Erreur lors de la restauration de la note'
        );
        this.emitNotesUpdated(geocacheId);
        return response;
    }

    async restoreGcNoteRevision(geocacheId: number, revisionId: number): Promise<SyncNoteToGeocachingResponse> {
        const response = await this.apiClient.requestJson<SyncNoteToGeocachingResponse>(
            `/api/geocaches/${geocacheId}/gc-note-history/${revisionId}/restore`,
            this.apiClient.createJsonInit('POST', {}),
            'Erreur lors de la restauration de la note Geocaching.com'
        );
        this.emitNotesUpdated(geocacheId);
        return response;
    }
}
