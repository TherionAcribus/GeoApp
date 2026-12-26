import { inject, injectable } from '@theia/core/shared/inversify';
import { BackendApiClient } from './backend-api-client';
import { LogsRecentSummaryApiResponse } from './geocache-logs-summary';

export interface SaveWaypointInput {
    prefix?: string;
    lookup?: string;
    name?: string;
    type?: string;
    gc_coords?: string;
    note?: string;
    note_override?: string;
}

export interface UpdateDescriptionInput {
    description_override_raw?: string;
    description_override_html?: string;
}

export interface UpdateTranslatedContentInput {
    description_override_html?: string;
    description_override_raw?: string;
    hints_decoded_override?: string;
    waypoints?: Array<{ id: number; note_override: string }>;
}

export interface OwnerIdentityResponse {
    id?: number;
    gc_code?: string;
    owner?: string;
    owner_guid?: string | null;
    /** true si le backend est alle relire le listing pour cette reponse. */
    scraped?: boolean;
}

export interface ArchiveStatusResponse {
    exists?: boolean;
    needs_sync?: boolean;
    updated_at?: string;
}

export interface ArchiveSyncResponse {
    synced?: boolean;
    archive?: {
        updated_at?: string;
    };
}

@injectable()
export class GeocacheDetailsService {
    constructor(
        @inject(BackendApiClient) protected readonly apiClient: BackendApiClient
    ) {}

    async saveWaypoint<T = unknown>(
        geocacheId: number,
        waypointId: number | 'new' | undefined,
        payload: SaveWaypointInput
    ): Promise<T | undefined> {
        const isCreate = waypointId === undefined || waypointId === 'new';
        const path = isCreate
            ? `/api/geocaches/${geocacheId}/waypoints`
            : `/api/geocaches/${geocacheId}/waypoints/${waypointId}`;
        const method = isCreate ? 'POST' : 'PUT';
        return this.apiClient.requestOptionalJson<T>(
            path,
            this.apiClient.createJsonInit(method, payload),
            'Erreur lors de la sauvegarde du waypoint'
        );
    }

    async updateDescription(geocacheId: number, payload: UpdateDescriptionInput): Promise<void> {
        await this.apiClient.requestVoid(
            `/api/geocaches/${geocacheId}/description`,
            this.apiClient.createJsonInit('PUT', payload),
            'Erreur lors de la mise à jour de la description'
        );
    }

    async resetDescription(geocacheId: number): Promise<void> {
        await this.apiClient.requestVoid(
            `/api/geocaches/${geocacheId}/reset-description`,
            { method: 'POST' },
            'Erreur lors de la réinitialisation de la description'
        );
    }

    async resetCoordinates(geocacheId: number): Promise<void> {
        await this.apiClient.requestVoid(
            `/api/geocaches/${geocacheId}/reset-coordinates`,
            { method: 'POST' },
            'Erreur lors de la réinitialisation des coordonnées'
        );
    }

    async pushCorrectedCoordinates<T = { error?: string }>(geocacheId: number): Promise<T | undefined> {
        return this.apiClient.requestOptionalJson<T>(
            `/api/geocaches/${geocacheId}/push-corrected-coordinates`,
            { method: 'POST' },
            'Erreur lors de l\'envoi des coordonnées corrigées'
        );
    }

    async updateSolvedStatus<T = { auto_push?: unknown }>(
        geocacheId: number,
        solvedStatus: 'not_solved' | 'in_progress' | 'solved'
    ): Promise<T | undefined> {
        return this.apiClient.requestOptionalJson<T>(
            `/api/geocaches/${geocacheId}/solved-status`,
            this.apiClient.createJsonInit('PUT', { solved_status: solvedStatus }),
            'Erreur lors de la mise à jour du statut'
        );
    }

    /** Retente les envois automatiques de coordonnées corrigés en échec —
     * tous (au démarrage) ou ceux d'une seule cache (à l'ouverture de sa fiche). */
    async retryPendingCoordinatePushes<T = { outcomes?: Array<{ gc_code?: string; ok?: boolean; dropped?: boolean; error?: string }> }>(
        geocacheId?: number
    ): Promise<T | undefined> {
        return this.apiClient.requestOptionalJson<T>(
            '/api/geocaches/pending-pushes/retry',
            this.apiClient.createJsonInit('POST', geocacheId ? { geocache_id: geocacheId } : {}),
            "Erreur lors de la nouvelle tentative d'envoi des coordonnées"
        );
    }

    async updateTranslatedContent(
        geocacheId: number,
        payload: UpdateTranslatedContentInput
    ): Promise<void> {
        await this.apiClient.requestVoid(
            `/api/geocaches/${geocacheId}/translated-content`,
            this.apiClient.createJsonInit('PUT', payload),
            'Erreur lors de l\'enregistrement du contenu traduit'
        );
    }

    async pushWaypointCoordinates<T = { error?: string }>(
        geocacheId: number,
        waypointId: number
    ): Promise<T | undefined> {
        return this.apiClient.requestOptionalJson<T>(
            `/api/geocaches/${geocacheId}/waypoints/${waypointId}/push-coordinates`,
            { method: 'POST' },
            'Erreur lors de l\'envoi des coordonnées du waypoint'
        );
    }

    async getArchiveStatus<T extends ArchiveStatusResponse = ArchiveStatusResponse>(gcCode: string): Promise<T | undefined> {
        const response = await this.apiClient.request(`/api/archive/${encodeURIComponent(gcCode)}/status`);
        if (!response.ok) {
            return undefined;
        }
        return this.apiClient.readOptionalJson<T>(response);
    }

    async syncArchive<T extends ArchiveSyncResponse = ArchiveSyncResponse>(gcCode: string): Promise<T | undefined> {
        return this.apiClient.requestOptionalJson<T>(
            `/api/archive/${encodeURIComponent(gcCode)}/sync`,
            { method: 'POST' },
            'Erreur lors de la synchronisation de l\'archive'
        );
    }

    async getRecentLogsSummary(
        geocacheId: number,
        count: number
    ): Promise<LogsRecentSummaryApiResponse | undefined> {
        return this.apiClient.requestOptionalJson<LogsRecentSummaryApiResponse>(
            `/api/geocaches/${geocacheId}/logs/recent-summary?count=${count}`,
            {},
            'Erreur lors du chargement du résumé des logs'
        );
    }

    /**
     * Pseudo et GUID du proprietaire. Le backend relit le listing si le GUID
     * manque en base (geocaches importees avant son introduction), puis le
     * memorise : les appels suivants sont servis depuis la base.
     */
    async getOwnerIdentity(geocacheId: number): Promise<OwnerIdentityResponse | undefined> {
        return this.apiClient.requestOptionalJson<OwnerIdentityResponse>(
            `/api/geocaches/${geocacheId}/owner-link`,
            {},
            'Erreur lors de la récupération du profil du propriétaire'
        );
    }

    async resolveWorkflow<T>(geocacheId: number): Promise<T> {
        return this.apiClient.requestJson<T>(
            '/api/plugins/workflow/resolve',
            this.apiClient.createJsonInit('POST', { geocache_id: geocacheId }),
            'Erreur lors de la résolution du workflow'
        );
    }

    /**
     * Apercu leger du workflow principal (kind + confiance), sans construire les
     * payloads ni executer de plugin. Utilise pour l'apercu de routage du Chat IA.
     */
    async previewWorkflow<T>(geocacheId: number): Promise<T> {
        return this.apiClient.requestJson<T>(
            '/api/plugins/workflow/preview',
            this.apiClient.createJsonInit('POST', { geocache_id: geocacheId }),
            'Erreur lors de l\'aperçu du workflow'
        );
    }
}
