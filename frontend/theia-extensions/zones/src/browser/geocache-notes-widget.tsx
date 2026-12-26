import * as React from 'react';
import { injectable, inject } from '@theia/core/shared/inversify';
import { ConfirmDialog, Dialog } from '@theia/core/lib/browser';
import { ReactWidget } from '@theia/core/lib/browser/widgets/react-widget';
import { ConfirmSaveDialog } from '@theia/core/lib/browser/dialogs';
import { MessageService } from '@theia/core';
import { getErrorMessage } from './backend-api-client';
import { GeocacheNoteSyncConflictDecision, GeocacheNotesController } from './geocache-notes-controller';
import { GeocacheNotesView } from './geocache-notes-view';
import {
    GC_PERSONAL_NOTE_MAX_CHARS,
    GeocacheNoteDto,
    GeocacheNoteHistoryItem,
    GeocacheNotesApiResponse,
    GlobalNoteDto,
    GeocacheNoteType,
    HypothesisType,
    SyncFromGeocachingResponse,
    SyncNoteToGeocachingResponse
} from './geocache-notes-types';
import { isHypothesisType } from './resolution-notes';
import { GeocachesService } from './geocaches-service';
import { GeocacheImagesService } from './geocache-images-service';
import { GeoAppWidgetEventsService } from './geoapp-widget-events-service';
import { formatDdmCoordinate, NoteCoordinate } from './note-coordinates';
import { describeAutoPushOutcome } from './auto-push-report';
import { GeocacheWaypoint } from './geocache-details-types';
import { GeocacheTabsManager } from './geocache-tabs-manager';

// Types minimaux pour l'integration avec le module de recherche GeoApp
// (duck-typed : le SearchService detecte getSearchableContent via typeof check).
interface SearchableContent {
    id: string;
    text: string;
    element?: HTMLElement;
}

/** Brouillon persisté en localStorage, par géocache : survit au rechargement
 * de l'application. Ignoré au-delà de quelques jours. */
interface CarnetDraft {
    savedAt: number;
    newNoteContent?: string;
    newNoteType?: GeocacheNoteType;
    editingNoteId?: number;
    editingContent?: string;
    editingType?: GeocacheNoteType;
    isEditingGcNote?: boolean;
    editingGcNoteContent?: string;
}
interface SearchMatch {
    index: number;
    contentId: string;
    startOffset: number;
    endOffset: number;
    matchText: string;
}

@injectable()
export class GeocacheNotesWidget extends ReactWidget {
    static readonly ID = 'geocache.notes.widget';

    protected geocacheId?: number;
    protected geocacheCode?: string;
    protected geocacheName?: string;

    protected notes: GeocacheNoteDto[] = [];
    protected gcPersonalNote: string | null = null;
    protected gcPersonalNoteSyncedAt: string | null = null;
    protected gcPersonalNoteLastPushedAt: string | null = null;

    protected isLoading = false;
    protected isCreating = false;
    protected isSyncingFromGc = false;
    protected syncingNoteId?: number;
    protected isSavingEdit = false;
    protected pendingHypothesisNoteId?: number;
    // Invalide toute requête async lancée avant un changement de géocache.
    protected stateGeneration = 0;

    protected newNoteContent = '';
    protected newNoteType: GeocacheNoteType = 'user';

    protected editingNoteId?: number;
    protected editingContent = '';
    protected editingType: GeocacheNoteType = 'user';

    // Edition directe de la note personnelle GC.com (sans passer par une note app).
    protected isEditingGcNote = false;
    protected editingGcNoteContent = '';
    protected isSavingGcNote = false;

    // Historique restauration : versions archivees de la note GC.com et
    // snapshots des notes du carnet. Charge paresseusement au premier depliage.
    protected historyItems: GeocacheNoteHistoryItem[] = [];
    protected historyExpanded = false;
    protected isLoadingHistory = false;
    protected restoringHistoryId?: number;

    // Carnet global : onglet « Toutes les caches ». Recharge a chaque activation
    // de l'onglet et quand une mutation de notes est signalee pendant qu'il est visible.
    protected activeTab: 'current' | 'global' = 'current';
    protected globalNotes: GlobalNoteDto[] = [];
    protected isLoadingGlobal = false;
    protected globalLoadToken = 0;

    protected loadRequestToken = 0;

    // Stable callback references so memoized children (NoteItem) can bail out of re-renders.
    protected readonly handleSyncFromGeocaching = (): void => {
        // Bouton manuel : force le refresh (ignore le cache backend).
        void this.syncFromGeocaching(false, true);
    };
    protected readonly handleStartEditGcNote = (): void => {
        void this.startEditGcNote();
    };
    protected readonly handleCancelEditGcNote = (): void => {
        this.cancelEditGcNote();
    };
    protected readonly handleEditingGcNoteContentChange = (value: string): void => {
        this.editingGcNoteContent = value;
        this.update();
    };
    protected readonly handleSaveGcNote = (): void => {
        void this.saveGcNote();
    };
    protected readonly handleNewNoteContentChange = (value: string): void => {
        this.setNewNoteContent(value);
    };
    protected readonly handleNewNoteTypeChange = (value: GeocacheNoteType): void => {
        this.setNewNoteType(value);
    };
    protected readonly handleCreateNote = (): void => {
        void this.createNote();
    };
    protected readonly handleStartEdit = (note: GeocacheNoteDto): void => {
        this.startEdit(note);
    };
    protected readonly handleDeleteNote = (note: GeocacheNoteDto): void => {
        void this.deleteNote(note);
    };
    protected readonly handleTogglePinNote = (note: GeocacheNoteDto): void => {
        void this.togglePinNote(note);
    };
    protected readonly handleExportNotes = (): void => {
        void this.exportNotes();
    };
    protected readonly handleExportAllNotes = (): void => {
        void this.exportAllNotes();
    };
    protected readonly handleImportNotes = (): void => {
        this.pickAndImportNotes();
    };
    protected readonly handleSyncNoteToGeocaching = (note: GeocacheNoteDto): void => {
        void this.syncNoteToGeocaching(note);
    };
    protected readonly handleEditingContentChange = (value: string): void => {
        this.setEditingContent(value);
    };
    protected readonly handleEditingTypeChange = (value: GeocacheNoteType): void => {
        this.setEditingType(value);
    };
    protected readonly handleCancelEdit = (): void => {
        this.cancelEdit();
    };
    protected readonly handleSaveEdit = (): void => {
        void this.saveEdit();
    };
    protected readonly handleHypothesisStatus = (note: GeocacheNoteDto, next: HypothesisType): void => {
        void this.setHypothesisStatus(note, next);
    };
    protected readonly handleToggleHistory = (): void => {
        this.historyExpanded = !this.historyExpanded;
        this.update();
        if (this.historyExpanded) {
            void this.loadHistory();
        }
    };
    protected readonly handleRestoreHistoryItem = (item: GeocacheNoteHistoryItem): void => {
        void this.restoreHistoryItem(item);
    };
    protected readonly handleCreateWaypointAtCoordinate = (coordinate: NoteCoordinate): void => {
        if (this.geocacheId) {
            void this.createWaypointAtGeocache(this.geocacheId, coordinate);
        }
    };
    protected readonly handleSetCorrectedCoordinates = (coordinate: NoteCoordinate): void => {
        if (this.geocacheId) {
            void this.setCorrectedCoordinatesFromNote(this.geocacheId, coordinate);
        }
    };
    protected readonly handleTabChange = (tab: 'current' | 'global'): void => {
        if (tab === this.activeTab) {
            return;
        }
        this.activeTab = tab;
        this.update();
        if (tab === 'global') {
            // Recharge a chaque activation : les notes des autres caches ont pu
            // changer pendant que l'onglet etait invisible (chat IA, autre cache).
            void this.loadGlobalNotes();
        }
    };
    protected readonly handleRefreshGlobal = (): void => {
        void this.loadGlobalNotes();
    };
    protected readonly handleOpenGeocache = (geocacheId: number, name: string): void => {
        this.geocacheTabsManager.openGeocacheDetails({ geocacheId, name })
            .catch(e => console.error('[GeocacheNotesWidget] openGeocacheDetails failed:', e));
    };
    protected readonly handleGlobalCreateWaypoint = (geocacheId: number, coordinate: NoteCoordinate): void => {
        void this.createWaypointAtGeocache(geocacheId, coordinate);
    };
    protected readonly handleGlobalSetCorrected = (geocacheId: number, coordinate: NoteCoordinate): void => {
        void this.setCorrectedCoordinatesFromNote(geocacheId, coordinate);
    };

    /** Création bas niveau : pas de notification, pas de message — c'est
     * l'appelant qui décide du retour utilisateur et des événements. */
    protected async postWaypointAtCoordinate(geocacheId: number, coordinate: NoteCoordinate): Promise<GeocacheWaypoint | undefined> {
        const canonical = formatDdmCoordinate(coordinate.latitude, coordinate.longitude);
        try {
            return await this.geocachesService.createWaypoint<GeocacheWaypoint>(geocacheId, {
                name: 'Point (note)',
                gc_coords: canonical,
                note: coordinate.raw === canonical
                    ? undefined
                    : `Forme écrite dans la note : ${coordinate.raw}`,
            });
        } catch (error) {
            console.error('[GeocacheNotesWidget] Failed to create waypoint from coordinate:', error);
            this.messages.error(getErrorMessage(error, 'Impossible de créer le waypoint'));
            return undefined;
        }
    }

    /** Crée un waypoint à partir de coordonnées détectées dans une note.
     * gc_coords est normalisé en DDM canonique : le backend ne parse que ce
     * format strict (re.fullmatch) — le texte brut détecté (DMS, variantes)
     * produirait un waypoint sans lat/lon. La forme d'origine reste tracée
     * dans la note du waypoint. */
    protected async createWaypointAtGeocache(geocacheId: number, coordinate: NoteCoordinate): Promise<void> {
        const waypoint = await this.postWaypointAtCoordinate(geocacheId, coordinate);
        if (!waypoint) {
            return;
        }
        this.widgetEventsService.notifyGeocacheChanged({ geocacheId, reason: 'waypoint-created', source: 'details' });
        this.messages.info(`Waypoint créé : ${formatDdmCoordinate(coordinate.latitude, coordinate.longitude)}`);
    }

    /** Définit des coordonnées détectées dans une note comme coordonnées
     * corrigées : crée d'abord le waypoint (l'endpoint de correction exige un
     * waypoint — il reste visible dans la liste, ce qui garde la trace). */
    protected async setCorrectedCoordinatesFromNote(geocacheId: number, coordinate: NoteCoordinate): Promise<void> {
        const dialog = new ConfirmDialog({
            title: 'Définir comme coordonnées corrigées',
            msg: `Voulez-vous définir ${formatDdmCoordinate(coordinate.latitude, coordinate.longitude)} comme coordonnées corrigées de la géocache ? ` +
                'Un waypoint correspondant sera créé.',
            ok: 'Confirmer',
            cancel: Dialog.CANCEL
        });
        if (!(await dialog.open())) {
            return;
        }
        const waypoint = await this.postWaypointAtCoordinate(geocacheId, coordinate);
        if (!waypoint || waypoint.id === undefined) {
            return;
        }
        try {
            const response = await this.geocachesService.setWaypointAsCorrectedCoords(geocacheId, waypoint.id);
            // Un seul événement : la correction implique la création.
            this.widgetEventsService.notifyGeocacheChanged({ geocacheId, reason: 'corrected-coordinates-updated', source: 'details' });
            this.messages.info(`Coordonnées corrigées définies : ${formatDdmCoordinate(coordinate.latitude, coordinate.longitude)}`);
            // L'envoi automatique a pu se déclencher côté backend (préférence) :
            // son outcome est visible, notamment l'échec mémorisé pour retry.
            const autoPush = describeAutoPushOutcome(response);
            if (autoPush) {
                if (autoPush.kind === 'info') {
                    this.messages.info(autoPush.text);
                } else {
                    this.messages.warn(autoPush.text);
                }
            }
        } catch (error) {
            console.error('[GeocacheNotesWidget] Failed to set corrected coordinates:', error);
            this.messages.error(getErrorMessage(error, 'Impossible de définir les coordonnées corrigées'));
        }
    }

    constructor(
        @inject(MessageService) protected readonly messages: MessageService,
        @inject(GeocacheNotesController) protected readonly notesController: GeocacheNotesController,
        @inject(GeocachesService) protected readonly geocachesService: GeocachesService,
        @inject(GeocacheImagesService) protected readonly geocacheImagesService: GeocacheImagesService,
        @inject(GeoAppWidgetEventsService) protected readonly widgetEventsService: GeoAppWidgetEventsService,
        @inject(GeocacheTabsManager) protected readonly geocacheTabsManager: GeocacheTabsManager
    ) {
        super();
        this.id = GeocacheNotesWidget.ID;
        this.title.label = 'Carnet de résolution';
        this.title.caption = 'Notes de la geocache';
        this.title.closable = true;
        this.title.iconClass = 'fa fa-sticky-note';
        this.addClass('theia-geocache-notes-widget');
        if (typeof window !== 'undefined') {
            window.addEventListener('geoapp-geocache-notes-updated', this.handleNotesUpdatedEvent);
        }
    }

    protected override onBeforeDetach(msg: any): void {
        if (typeof window !== 'undefined') {
            window.removeEventListener('geoapp-geocache-notes-updated', this.handleNotesUpdatedEvent);
        }
        super.onBeforeDetach(msg);
    }

    protected static readonly DRAFT_TTL_MS = 7 * 24 * 3600 * 1000;

    /**
     * Persiste le brouillon dans localStorage. Appelé depuis update() — point
     * de passage obligé de toutes les mutations d'état du widget — ce qui
     * garantit qu'aucun chemin de saisie ne peut être oublié. Le coût est
     * négligeable : quelques centaines d'octets par frappe.
     */
    override update(): void {
        this.persistDraft();
        super.update();
    }

    protected persistDraft(): void {
        if (typeof localStorage === 'undefined' || !this.geocacheId) {
            return;
        }
        const key = `geoapp.carnet.draft.${this.geocacheId}`;
        try {
            const hasDraft = this.newNoteContent.trim().length > 0
                || this.editingNoteId !== undefined
                || this.isEditingGcNote;
            if (!hasDraft) {
                localStorage.removeItem(key);
                return;
            }
            const draft: CarnetDraft = {
                savedAt: Date.now(),
                newNoteContent: this.newNoteContent,
                newNoteType: this.newNoteType,
                editingNoteId: this.editingNoteId,
                editingContent: this.editingContent,
                editingType: this.editingType,
                isEditingGcNote: this.isEditingGcNote,
                editingGcNoteContent: this.editingGcNoteContent,
            };
            localStorage.setItem(key, JSON.stringify(draft));
        } catch {
            // Quota ou sérialisation : le brouillon est un confort, jamais une erreur.
        }
    }

    protected restoreDraft(): void {
        if (typeof localStorage === 'undefined' || !this.geocacheId) {
            return;
        }
        const key = `geoapp.carnet.draft.${this.geocacheId}`;
        try {
            const raw = localStorage.getItem(key);
            if (!raw) {
                return;
            }
            const draft = JSON.parse(raw) as CarnetDraft;
            if (!draft.savedAt || Date.now() - draft.savedAt > GeocacheNotesWidget.DRAFT_TTL_MS) {
                localStorage.removeItem(key);
                return;
            }
            this.newNoteContent = draft.newNoteContent || '';
            this.newNoteType = draft.newNoteType || 'user';
            if (draft.editingNoteId !== undefined) {
                this.editingNoteId = draft.editingNoteId;
                this.editingContent = draft.editingContent || '';
                this.editingType = draft.editingType || 'user';
            }
            if (draft.isEditingGcNote) {
                this.isEditingGcNote = true;
                this.editingGcNoteContent = draft.editingGcNoteContent || '';
            }
        } catch {
            // JSON corrompu ou illisible : on repart d'un brouillon vide.
        }
    }

    /** Ajoute un extrait au brouillon de nouvelle note (sans écraser le texte existant, sans sauvegarder). */
    private appendExcerpt(text?: string): void {
        if (!text?.trim()) {
            return;
        }
        // Un extrait de description devient un Indice, mais seulement pour un
        // brouillon vide encore sur le type par défaut : un brouillon en cours
        // ou un type déjà choisi n'est jamais perdu.
        if (!this.newNoteContent.trim() && this.newNoteType === 'user') {
            this.newNoteType = 'clue';
        }
        this.setNewNoteContent(this.newNoteContent ? this.newNoteContent + '\n\n' + text : text);
    }

    async setGeocache(params: { geocacheId: number; gcCode?: string; name?: string; excerpt?: string }): Promise<void> {
        // Même géocache : pas de rechargement ; on ajoute juste l'extrait au brouillon.
        if (this.geocacheId === params.geocacheId) {
            this.appendExcerpt(params.excerpt);
            return;
        }

        // Pas de confirmation d'abandon de brouillon : il est persisté en
        // continu dans localStorage et restauré au retour sur cette géocache,
        // changer de cache ne fait plus rien perdre.
        this.geocacheId = params.geocacheId;
        this.geocacheCode = params.gcCode;
        this.geocacheName = params.name;
        this.resetWidgetState();
        // Restaurer avant tout update() : un rendu intermédiaire avec l'état
        // vide persisterait cet état vide par-dessus le brouillon sauvegardé.
        this.restoreDraft();
        this.title.label = params.gcCode ? `Carnet · ${params.gcCode}` : 'Carnet de résolution';
        this.appendExcerpt(params.excerpt);

        // On chaîne load -> sync : si les deux tournent en parallèle et que la sync
        // (rapide) termine avant le load (qui renvoie aussi gc_personal_note depuis
        // la BDD), applyNotesData() écraserait la valeur fraîche de la sync avec une
        // valeur périmée. En attendant la fin du load, on garantit que la sync est
        // la dernière à écrire dans gcPersonalNote.
        await this.loadNotes();

        // La géocache a pu changer pendant le load (un autre setGeocache a déclenché) :
        // ne pas lancer la sync sur une géocache qu'on n'affiche plus.
        if (this.geocacheId !== params.geocacheId) {
            return;
        }

        if (this.notesController.getGcPersonalNoteAutoSyncMode() === 'onNotesOpen') {
            void this.syncFromGeocaching(true);
        }
    }

    protected resetWidgetState(): void {
        this.stateGeneration += 1;
        this.pendingHypothesisNoteId = undefined;
        this.isSavingEdit = false;
        this.notes = [];
        this.gcPersonalNote = null;
        this.gcPersonalNoteSyncedAt = null;
        this.gcPersonalNoteLastPushedAt = null;
        this.isLoading = false;
        this.isCreating = false;
        this.isSyncingFromGc = false;
        this.syncingNoteId = undefined;
        this.newNoteContent = '';
        this.newNoteType = 'user';
        this.editingNoteId = undefined;
        this.editingContent = '';
        this.editingType = 'user';
        this.isEditingGcNote = false;
        this.editingGcNoteContent = '';
        this.isSavingGcNote = false;
        this.historyItems = [];
        this.historyExpanded = false;
        this.isLoadingHistory = false;
        this.restoringHistoryId = undefined;
    }

    protected applyNotesData(data: GeocacheNotesApiResponse): void {
        this.geocacheCode = data.gc_code;
        this.geocacheName = data.name;
        this.notes = Array.isArray(data.notes) ? data.notes : [];
        this.gcPersonalNote = data.gc_personal_note;
        this.gcPersonalNoteSyncedAt = data.gc_personal_note_synced_at;
        this.gcPersonalNoteLastPushedAt = data.gc_personal_note_last_pushed_at;
    }

    protected applyGcPersonalNoteState(data: {
        gc_personal_note?: string | null;
        gc_personal_note_synced_at?: string | null;
        gc_personal_note_last_pushed_at?: string | null;
    }): void {
        if (data.gc_personal_note !== undefined) {
            this.gcPersonalNote = data.gc_personal_note;
        }
        if (data.gc_personal_note_synced_at !== undefined) {
            this.gcPersonalNoteSyncedAt = data.gc_personal_note_synced_at;
        }
        if (data.gc_personal_note_last_pushed_at !== undefined) {
            this.gcPersonalNoteLastPushedAt = data.gc_personal_note_last_pushed_at;
        }
    }

    protected setNewNoteContent(value: string): void {
        this.newNoteContent = value;
        this.update();
    }

    protected setNewNoteType(value: GeocacheNoteType): void {
        this.newNoteType = value;
        this.update();
    }

    protected setEditingContent(value: string): void {
        this.editingContent = value;
        this.update();
    }

    protected setEditingType(value: GeocacheNoteType): void {
        this.editingType = value;
        this.update();
    }

    /** Charge le carnet global. Le token invalide tout chargement en vol :
     * le dernier appel gagne (meme logique que loadNotes). */
    protected async loadGlobalNotes(): Promise<void> {
        const requestToken = ++this.globalLoadToken;
        this.isLoadingGlobal = true;
        this.update();
        try {
            const data = await this.notesController.listAllNotes();
            if (requestToken !== this.globalLoadToken) {
                return;
            }
            this.globalNotes = data.notes;
        } catch (error) {
            if (requestToken !== this.globalLoadToken) {
                return;
            }
            console.error('[GeocacheNotesWidget] Failed to load global notes:', error);
            this.messages.error(getErrorMessage(error, 'Impossible de charger le carnet global'));
        } finally {
            if (requestToken === this.globalLoadToken) {
                this.isLoadingGlobal = false;
                this.update();
            }
        }
    }

    /** Une mutation de notes (chat IA, autre surface) pendant que l'onglet
     * global est visible : on recharge pour rester a jour. */
    protected readonly handleNotesUpdatedEvent = (): void => {
        if (this.activeTab === 'global') {
            void this.loadGlobalNotes();
        }
    };

    protected async loadNotes(): Promise<void> {
        const geocacheId = this.geocacheId;
        if (!geocacheId) {
            return;
        }

        // Pas de garde sur isLoading : le token ci-dessous invalide tout load en vol
        // (le dernier appel gagne). Un garde isLoading ferait que le refresh déclenché
        // par createNote/updateNote/deleteNote serait silencieusement ignoré si un load
        // initial était encore en vol, et la nouvelle note n'apparaîtrait pas.
        const requestToken = ++this.loadRequestToken;
        this.isLoading = true;
        this.update();

        try {
            const data = await this.notesController.loadNotes(geocacheId);
            if (requestToken !== this.loadRequestToken || geocacheId !== this.geocacheId) {
                return;
            }
            this.applyNotesData(data);
            // loadNotes() est relancé après chaque mutation (création, édition,
            // suppression, envoi) : l'historique déplié se rafraîchit en même
            // temps, sans requête supplémentaire tant qu'il est replié.
            if (this.historyExpanded) {
                void this.loadHistory();
            }
        } catch (error) {
            if (requestToken !== this.loadRequestToken || geocacheId !== this.geocacheId) {
                return;
            }
            console.error('[GeocacheNotesWidget] Failed to load notes:', error);
            this.messages.error(getErrorMessage(error, 'Impossible de charger les notes'));
        } finally {
            if (requestToken === this.loadRequestToken) {
                this.isLoading = false;
                this.update();
            }
        }
    }

    protected async loadHistory(): Promise<void> {
        const geocacheId = this.geocacheId;
        if (!geocacheId) {
            return;
        }
        this.isLoadingHistory = true;
        this.update();
        try {
            const data = await this.notesController.getNotesHistory(geocacheId);
            if (geocacheId !== this.geocacheId) {
                return;
            }
            this.historyItems = Array.isArray(data.items) ? data.items : [];
        } catch (error) {
            if (geocacheId !== this.geocacheId) {
                return;
            }
            console.error('[GeocacheNotesWidget] Failed to load notes history:', error);
            this.messages.error(getErrorMessage(error, 'Impossible de charger l\'historique'));
        } finally {
            if (geocacheId === this.geocacheId) {
                this.isLoadingHistory = false;
                this.update();
            }
        }
    }

    protected async restoreHistoryItem(item: GeocacheNoteHistoryItem): Promise<void> {
        const geocacheId = this.geocacheId;
        if (!geocacheId || this.restoringHistoryId !== undefined) {
            return;
        }

        // Restaurer une version GC.com la renvoie vers GC.com : c'est un appel
        // réseau qui écrase la note en ligne, on confirme. La version actuelle
        // est archivée à son tour par le backend, donc l'opération est réversible.
        if (item.kind === 'gc_note') {
            const dialog = new ConfirmDialog({
                title: 'Restaurer cette version ?',
                msg: 'Cette version sera renvoyée vers Geocaching.com et remplacera la note actuelle. ' +
                    'La note actuelle sera archivée à son tour : la restauration est réversible.',
                ok: 'Restaurer',
                cancel: Dialog.CANCEL
            });
            if (!(await dialog.open())) {
                return;
            }
        }

        this.restoringHistoryId = item.id;
        this.update();
        try {
            if (item.kind === 'gc_note') {
                const result = await this.notesController.restoreGcNoteRevision(geocacheId, item.id);
                if (geocacheId !== this.geocacheId) {
                    return;
                }
                this.applyGcPersonalNoteState(result);
                this.messages.info('Version restaurée sur Geocaching.com');
            } else {
                const result = await this.notesController.restoreNoteRevision(item.id, geocacheId);
                if (geocacheId !== this.geocacheId) {
                    return;
                }
                this.messages.info(result.restored === 'recreated' ? 'Note recréée' : 'Version restaurée');
            }
            // Recharge notes + historique (les deux viennent de changer).
            await this.loadNotes();
        } catch (error) {
            if (geocacheId !== this.geocacheId) {
                return;
            }
            console.error('[GeocacheNotesWidget] Failed to restore:', error);
            this.messages.error(getErrorMessage(error, 'Impossible de restaurer cette version'));
        } finally {
            if (geocacheId === this.geocacheId) {
                this.restoringHistoryId = undefined;
                this.update();
            }
        }
    }

    protected async createNote(): Promise<void> {
        const geocacheId = this.geocacheId;
        const generation = this.stateGeneration;
        if (!geocacheId || this.isCreating) {
            return;
        }

        const content = this.newNoteContent.trim();
        if (!content) {
            this.messages.warn('Contenu de la note requis');
            return;
        }
        const draftContent = this.newNoteContent;
        const draftType = this.newNoteType;

        this.isCreating = true;
        this.update();

        try {
            const createdNote = await this.notesController.createNote(geocacheId, content, draftType);
            if (geocacheId !== this.geocacheId || generation !== this.stateGeneration) {
                return;
            }
            // On ne vide le brouillon que si contenu ET type sont inchangés
            // depuis l'envoi : toute saisie ou tout changement de type pendant
            // la requête est conservé.
            if (this.newNoteContent === draftContent && this.newNoteType === draftType) {
                this.newNoteContent = '';
                this.newNoteType = 'user';
            }
            // Mise a jour locale : la plus recente en tete (tri created_at desc
            // de l'API), sans recharger ni risquer de doublon d'id.
            this.notes = [createdNote, ...this.notes.filter(n => n.id !== createdNote.id)];
            this.update();
            this.messages.info('Note creee');
        } catch (error) {
            if (geocacheId !== this.geocacheId || generation !== this.stateGeneration) {
                return;
            }
            console.error('[GeocacheNotesWidget] Failed to create note:', error);
            this.messages.error(getErrorMessage(error, 'Impossible de creer la note'));
        } finally {
            if (geocacheId === this.geocacheId && generation === this.stateGeneration) {
                this.isCreating = false;
                this.update();
            }
        }
    }

    protected startEdit(note: GeocacheNoteDto): void {
        // Une seule édition à la fois, et jamais pendant le PUT de statut de
        // cette note (le retour écraserait l'éditeur ou inversement).
        if (note.source !== 'user' || this.editingNoteId !== undefined
            || this.pendingHypothesisNoteId === note.id) {
            return;
        }
        this.editingNoteId = note.id;
        this.editingContent = note.content || '';
        // On conserve le type exact (clue, hypothesis_validated…) : la vue
        // propose les catégories usuelles et saveEdit préserve le statut d'une
        // hypothèse qui reste une hypothèse.
        this.editingType = (note.note_type || 'user') as GeocacheNoteType;
        this.update();
    }

    protected cancelEdit(): void {
        this.editingNoteId = undefined;
        this.editingContent = '';
        this.editingType = 'user';
        this.update();
    }

    protected async saveEdit(): Promise<void> {
        const noteId = this.editingNoteId;
        const geocacheId = this.geocacheId;
        const generation = this.stateGeneration;
        if (!noteId || this.isSavingEdit) {
            return;
        }

        const content = this.editingContent.trim();
        if (!content) {
            this.messages.warn('Contenu de la note requis');
            return;
        }

        // Une hypothèse qui reste classée « Hypothèse » conserve son statut
        // (validée/écartée) : le sélecteur de catégorie ne doit pas réinitialiser.
        const original = this.notes.find(n => n.id === noteId);
        const typeToSend = original && isHypothesisType(original.note_type) && this.editingType === 'hypothesis'
            ? original.note_type as GeocacheNoteType
            : this.editingType;

        this.isSavingEdit = true;
        this.update();

        try {
            const updatedNote = await this.notesController.updateNote(noteId, content, typeToSend, geocacheId);
            if (geocacheId !== this.geocacheId || generation !== this.stateGeneration) {
                return;
            }
            // On ne ferme l'éditeur que si cette note y est encore : une autre
            // édition démarrée entre-temps n'est pas annulée.
            if (this.editingNoteId === noteId) {
                this.cancelEdit();
            }
            this.notes = this.notes.map(n => n.id === noteId ? updatedNote : n);
            this.update();
            this.messages.info('Note mise à jour');
        } catch (error) {
            if (geocacheId !== this.geocacheId || generation !== this.stateGeneration) {
                return;
            }
            console.error('[GeocacheNotesWidget] Failed to update note:', error);
            this.messages.error(getErrorMessage(error, 'Impossible de mettre à jour la note'));
        } finally {
            if (geocacheId === this.geocacheId && generation === this.stateGeneration) {
                this.isSavingEdit = false;
                this.update();
            }
        }
    }

    /** Transition de statut d'une hypothèse : PUT note_type uniquement, verrou
     * par note, état conservé en cas d'erreur, aucun impact sur la fiche. */
    protected async setHypothesisStatus(note: GeocacheNoteDto, next: HypothesisType): Promise<void> {
        const geocacheId = this.geocacheId;
        const generation = this.stateGeneration;
        if (!geocacheId || !note.id
            || note.source !== 'user'
            || !isHypothesisType(note.note_type)
            || this.editingNoteId === note.id
            || this.pendingHypothesisNoteId !== undefined) {
            return;
        }

        this.pendingHypothesisNoteId = note.id;
        this.update();

        try {
            const updatedNote = await this.notesController.setHypothesisStatus(note.id, next, geocacheId);
            if (geocacheId !== this.geocacheId || generation !== this.stateGeneration) {
                return;
            }
            this.notes = this.notes.map(n => n.id === updatedNote.id ? updatedNote : n);
            this.update();
        } catch (error) {
            if (geocacheId !== this.geocacheId || generation !== this.stateGeneration) {
                return;
            }
            console.error('[GeocacheNotesWidget] Failed to set hypothesis status:', error);
            this.messages.error(getErrorMessage(error, 'Impossible de mettre à jour le statut de l’hypothèse'));
        } finally {
            if (geocacheId === this.geocacheId && generation === this.stateGeneration
                && this.pendingHypothesisNoteId === note.id) {
                this.pendingHypothesisNoteId = undefined;
                this.update();
            }
        }
    }

    protected async confirmDeleteNote(note: GeocacheNoteDto): Promise<boolean> {
        // Les notes non-user (EarthCoach, systeme) ne sont pas editables : leur
        // suppression est permise mais on demande une confirmation renforcee pour
        // eviter de perdre par un clic maladroit une note generee automatiquement.
        const isUserNote = note.source === 'user';
        const sourceLabel = note.source === 'earthcoach'
            ? 'EarthCoach'
            : note.note_type === 'system' ? 'système' : note.source;

        const introText = isUserNote
            ? 'Supprimer cette note ?'
            : `Cette note a été générée par ${sourceLabel} et n'est pas éditable. La supprimer est définitif. Continuer ?`;

        const dialog = new ConfirmDialog({
            title: isUserNote ? 'Supprimer la note' : `Supprimer la note ${sourceLabel} ?`,
            msg: this.buildDeleteConfirmMessage(introText, note.content || ''),
            ok: 'Supprimer',
            cancel: Dialog.CANCEL
        });
        return dialog.open();
    }

    protected buildDeleteConfirmMessage(intro: string, content: string): HTMLElement {
        const container = document.createElement('div');
        container.style.display = 'flex';
        container.style.flexDirection = 'column';
        container.style.gap = '8px';

        const introEl = document.createElement('p');
        introEl.textContent = intro;
        introEl.style.margin = '0';
        container.appendChild(introEl);

        // Extrait du contenu : on tronque a 200 caracteres et on ajoute une ellipse
        // si la note est plus longue, pour garder le dialogue lisible.
        const maxLen = 200;
        const excerpt = content.length > maxLen
            ? `${content.slice(0, maxLen)}…`
            : content;

        const previewEl = document.createElement('pre');
        previewEl.textContent = excerpt || '(vide)';
        previewEl.style.whiteSpace = 'pre-wrap';
        previewEl.style.wordBreak = 'break-word';
        previewEl.style.maxHeight = '100px';
        previewEl.style.overflow = 'auto';
        previewEl.style.padding = '8px';
        previewEl.style.borderRadius = '4px';
        previewEl.style.border = '1px solid var(--theia-panel-border)';
        previewEl.style.background = 'var(--theia-sideBar-background)';
        previewEl.style.fontSize = '12px';
        previewEl.style.margin = '0';
        container.appendChild(previewEl);

        return container;
    }

    protected async deleteNote(note: GeocacheNoteDto): Promise<void> {
        if (!note.id) {
            return;
        }
        if (!(await this.confirmDeleteNote(note))) {
            return;
        }

        try {
            await this.notesController.deleteNote(note.id, this.geocacheId);
            // Mise a jour locale : on retire la note supprimee sans recharger
            // toute la liste.
            this.notes = this.notes.filter(n => n.id !== note.id);
            this.update();
            this.messages.info('Note supprimee');
        } catch (error) {
            console.error('[GeocacheNotesWidget] Failed to delete note:', error);
            this.messages.error(getErrorMessage(error, 'Impossible de supprimer la note'));
        }
    }

    /** Télécharge une réponse d'export JSON (blob + nom du Content-Disposition). */
    protected async downloadExport(responsePromise: Promise<Response>, fallbackName: string): Promise<void> {
        try {
            const res = await responsePromise;
            const disposition = res.headers.get('Content-Disposition') || '';
            const match = /filename\s*=\s*"?([^";]+)"?/i.exec(disposition);
            const name = (match?.[1] || fallbackName).trim();
            const blob = await res.blob();
            const url = window.URL.createObjectURL(blob);
            const anchor = document.createElement('a');
            anchor.href = url;
            anchor.download = name;
            document.body.appendChild(anchor);
            anchor.click();
            anchor.remove();
            window.URL.revokeObjectURL(url);
            this.messages.info(`Export du carnet terminé : ${name}`);
        } catch (error) {
            console.error('[GeocacheNotesWidget] Export failed:', error);
            this.messages.error(getErrorMessage(error, 'Échec de l\'export du carnet'));
        }
    }

    protected async exportNotes(): Promise<void> {
        const geocacheId = this.geocacheId;
        if (!geocacheId) {
            return;
        }
        await this.downloadExport(
            this.notesController.exportNotes(geocacheId),
            `carnet-${this.geocacheCode ?? geocacheId}.json`
        );
    }

    protected async exportAllNotes(): Promise<void> {
        await this.downloadExport(this.notesController.exportAllNotes(), 'carnet-global.json');
    }

    /** Ouvre un sélecteur de fichier puis importe le JSON choisi. L'import est
     * strictement additif (jamais d'écrasement — doublons ignorés, note GC.com
     * non vidée préservée) : pas de dialogue de confirmation. */
    protected pickAndImportNotes(): void {
        const input = document.createElement('input');
        input.type = 'file';
        input.accept = '.json,application/json';
        input.onchange = () => {
            const file = input.files?.[0];
            if (file) {
                void this.performImport(file);
            }
        };
        input.click();
    }

    protected async performImport(file: File): Promise<void> {
        try {
            const text = await file.text();
            let payload: unknown;
            try {
                payload = JSON.parse(text);
            } catch {
                this.messages.error('Import impossible : le fichier n\'est pas un JSON valide.');
                return;
            }
            const report = await this.notesController.importNotes(payload);

            // Des notes ont pu être ajoutées à n'importe quelle cache :
            // rechargement de la cache courante comme du carnet global.
            await Promise.all([this.loadNotes(), this.loadGlobalNotes()]);

            const parts = [`${report.imported_notes} note(s) importée(s)`];
            if (report.skipped_duplicates) {
                parts.push(`${report.skipped_duplicates} doublon(s) ignoré(s)`);
            }
            if (report.personal_notes_imported) {
                parts.push(`${report.personal_notes_imported} note(s) GC.com restaurée(s)`);
            }
            const warnings: string[] = [];
            if (report.unknown_caches.length) {
                warnings.push(`caches inconnues : ${report.unknown_caches.join(', ')}`);
            }
            if (report.errors.length) {
                warnings.push(`${report.errors.length} note(s) en erreur (${report.errors[0]}${report.errors.length > 1 ? ', …' : ''})`);
            }
            const summary = parts.join(', ');
            if (warnings.length) {
                this.messages.warn(`Import terminé avec réserves — ${summary}. ${warnings.join(' ; ')}`);
            } else {
                this.messages.info(`Import terminé — ${summary}.`);
            }
        } catch (error) {
            console.error('[GeocacheNotesWidget] Import failed:', error);
            this.messages.error(getErrorMessage(error, 'Échec de l\'import du carnet'));
        }
    }

    /** Épingle/désépingle : le tri étant backend (épinglées en tête), on
     * recharge la liste plutôt que de le reproduire côté client. */
    protected async togglePinNote(note: GeocacheNoteDto): Promise<void> {
        const geocacheId = this.geocacheId;
        if (!geocacheId || !note.id) {
            return;
        }
        try {
            await this.notesController.setNotePinned(geocacheId, note.id, !note.pinned);
            await this.loadNotes();
        } catch (error) {
            console.error('[GeocacheNotesWidget] Failed to toggle pin:', error);
            this.messages.error(getErrorMessage(error, 'Impossible de changer l\'épinglage'));
        }
    }

    /** @returns true si la note fraîche a été appliquée à l'état du widget. */
    protected async syncFromGeocaching(silent: boolean = false, force: boolean = false): Promise<boolean> {
        const geocacheId = this.geocacheId;
        if (!geocacheId || this.isSyncingFromGc) {
            return false;
        }

        this.isSyncingFromGc = true;
        this.update();

        try {
            const data = await this.notesController.syncFromGeocaching(geocacheId, force);
            if (geocacheId !== this.geocacheId) {
                return false;
            }
            this.applyGcPersonalNoteState(data);
            if (!silent) {
                this.messages.info('Note Geocaching.com synchronisée');
            }
            return true;
        } catch (error) {
            console.error('[GeocacheNotesWidget] Failed to sync from Geocaching.com:', error);
            if (!silent) {
                this.messages.error(getErrorMessage(error, 'Impossible de synchroniser la note Geocaching.com'));
            }
            return false;
        } finally {
            if (geocacheId === this.geocacheId) {
                this.isSyncingFromGc = false;
                this.update();
            }
        }
    }

    protected async startEditGcNote(): Promise<void> {
        const generation = this.stateGeneration;
        if (!this.geocacheId || this.isSyncingFromGc) {
            return;
        }
        // Éditer la note GC.com, c'est la réécrire en entier à la sauvegarde :
        // partir du cache local risquerait d'écraser des changements faits sur
        // GC.com ou l'appli mobile. On force donc un import frais avant
        // d'ouvrir l'éditeur, et on renonce si la lecture échoue — la note en
        // cache n'est pas une base sûre d'édition.
        const synced = await this.syncFromGeocaching(true, true);
        if (generation !== this.stateGeneration) {
            return;
        }
        if (!synced) {
            this.messages.error(
                'Impossible de lire la note actuelle sur Geocaching.com : '
                + 'l\'édition est annulée pour ne pas risquer d\'écraser une version plus récente.'
            );
            return;
        }
        this.isEditingGcNote = true;
        this.editingGcNoteContent = this.gcPersonalNote || '';
        this.update();
    }

    protected cancelEditGcNote(): void {
        this.isEditingGcNote = false;
        this.editingGcNoteContent = '';
        this.update();
    }

    protected async saveGcNote(): Promise<void> {
        const geocacheId = this.geocacheId;
        if (!geocacheId || this.isSavingGcNote) {
            return;
        }

        this.isSavingGcNote = true;
        this.update();

        try {
            const data = await this.notesController.syncPersonalNoteToGeocaching(
                geocacheId,
                this.editingGcNoteContent
            );
            if (geocacheId !== this.geocacheId) {
                return;
            }
            this.applyGcPersonalNoteState(data);
            this.isEditingGcNote = false;
            this.editingGcNoteContent = '';
            this.messages.info('Note Geocaching.com mise à jour');
        } catch (error) {
            console.error('[GeocacheNotesWidget] Failed to save GC personal note:', error);
            this.messages.error(getErrorMessage(error, 'Impossible d\'envoyer la note vers Geocaching.com'));
        } finally {
            if (geocacheId === this.geocacheId) {
                this.isSavingGcNote = false;
                this.update();
            }
        }
    }

    protected async resolveSyncConflict(
        existingGcNote: string,
        newText: string
    ): Promise<GeocacheNoteSyncConflictDecision> {
        const dialog = new ConfirmSaveDialog({
            title: 'Note Geocaching.com existante',
            msg: this.buildSyncConflictMessage(existingGcNote, newText),
            cancel: Dialog.CANCEL,
            dontSave: 'Ajouter à la note existante',
            save: 'Remplacer la note existante'
        });
        const decision = await dialog.open();
        if (decision === undefined) {
            return 'cancel';
        }
        return decision === false ? 'append' : 'replace';
    }

    protected buildSyncConflictMessage(existingGcNote: string, newText: string): HTMLElement {
        const container = document.createElement('div');
        container.style.display = 'flex';
        container.style.flexDirection = 'column';
        container.style.gap = '12px';

        const intro = document.createElement('p');
        intro.textContent = 'Une note personnelle existe déjà sur Geocaching.com. Que souhaitez-vous faire avec la note sélectionnée ?';
        intro.style.margin = '0';
        container.appendChild(intro);

        const appendPreview = `${existingGcNote}\n\n${newText}`;
        container.appendChild(this.buildConflictPreviewBlock('Note existante sur GC.com', existingGcNote));
        container.appendChild(this.buildConflictPreviewBlock('Votre note à envoyer', newText));
        container.appendChild(this.buildConflictPreviewBlock('Résultat si « Ajouter »', appendPreview));
        container.appendChild(this.buildConflictPreviewBlock('Résultat si « Remplacer »', newText));

        // La limite GC.com est refusée par le backend : autant le dire ici,
        // avant que l'utilisateur ne choisisse une option vouée à l'échec.
        const warnings: string[] = [];
        if (appendPreview.length > GC_PERSONAL_NOTE_MAX_CHARS) {
            warnings.push(`« Ajouter » produirait ${appendPreview.length} caractères.`);
        }
        if (newText.length > GC_PERSONAL_NOTE_MAX_CHARS) {
            warnings.push(`« Remplacer » en produirait ${newText.length}.`);
        }
        if (warnings.length > 0) {
            const warningEl = document.createElement('p');
            warningEl.textContent = `${warnings.join(' ')} La limite de Geocaching.com est de `
                + `${GC_PERSONAL_NOTE_MAX_CHARS} caractères : l'envoi sera refusé.`;
            warningEl.style.margin = '0';
            warningEl.style.color = 'var(--theia-errorForeground)';
            container.appendChild(warningEl);
        }

        return container;
    }

    protected buildConflictPreviewBlock(label: string, content: string): HTMLElement {
        const block = document.createElement('div');
        block.style.display = 'flex';
        block.style.flexDirection = 'column';
        block.style.gap = '4px';

        const labelEl = document.createElement('div');
        labelEl.textContent = label;
        labelEl.style.fontWeight = 'bold';
        labelEl.style.fontSize = '12px';
        block.appendChild(labelEl);

        const contentEl = document.createElement('pre');
        contentEl.textContent = content || '(vide)';
        contentEl.style.whiteSpace = 'pre-wrap';
        contentEl.style.wordBreak = 'break-word';
        contentEl.style.maxHeight = '120px';
        contentEl.style.overflow = 'auto';
        contentEl.style.padding = '8px';
        contentEl.style.borderRadius = '4px';
        contentEl.style.border = '1px solid var(--theia-panel-border)';
        contentEl.style.background = 'var(--theia-sideBar-background)';
        contentEl.style.fontSize = '12px';
        contentEl.style.margin = '0';
        block.appendChild(contentEl);

        return block;
    }

    protected async syncNoteToGeocaching(note: GeocacheNoteDto): Promise<void> {
        const geocacheId = this.geocacheId;
        if (!geocacheId || note.source !== 'user') {
            return;
        }

        this.syncingNoteId = note.id;
        this.update();

        try {
            const result = await this.notesController.syncUserNoteToGeocaching(
                {
                    geocacheId,
                    note
                },
                (existingGcNote, newText) => this.resolveSyncConflict(existingGcNote, newText)
            );

            if (geocacheId !== this.geocacheId) {
                return;
            }

            if (result.syncedFromGeocaching) {
                this.applyGcPersonalNoteState(result.syncedFromGeocaching);
            }

            if (result.cancelled) {
                return;
            }

            if (result.syncedToGeocaching) {
                this.applyGcPersonalNoteState(result.syncedToGeocaching);
                this.messages.info('Note envoyée vers Geocaching.com');
            }
        } catch (error) {
            console.error('[GeocacheNotesWidget] Failed to sync note to Geocaching.com:', error);
            this.messages.error(getErrorMessage(error, 'Impossible d\'envoyer la note vers Geocaching.com'));
        } finally {
            if (this.syncingNoteId === note.id) {
                this.syncingNoteId = undefined;
                this.update();
            }
        }
    }

    protected render(): React.ReactNode {
        const geocacheId = this.geocacheId;
        return (
            <GeocacheNotesView
                // Remontée à chaque changement de géocache : réinitialise les
                // filtres locaux du carnet.
                key={this.geocacheId ?? 'none'}
                geocacheId={this.geocacheId}
                imageSupport={geocacheId ? {
                    listImages: () => this.geocacheImagesService.listImages(geocacheId),
                    uploadImage: (file: File) => this.geocacheImagesService.uploadImage(geocacheId, file, 'Image du carnet'),
                } : undefined}
                geocacheCode={this.geocacheCode}
                geocacheName={this.geocacheName}
                notes={this.notes}
                gcPersonalNote={this.gcPersonalNote}
                gcPersonalNoteSyncedAt={this.gcPersonalNoteSyncedAt}
                gcPersonalNoteLastPushedAt={this.gcPersonalNoteLastPushedAt}
                isLoading={this.isLoading}
                isCreating={this.isCreating}
                isSyncingFromGc={this.isSyncingFromGc}
                syncingNoteId={this.syncingNoteId}
                isSavingEdit={this.isSavingEdit}
                hypothesisPendingNoteId={this.pendingHypothesisNoteId}
                newNoteContent={this.newNoteContent}
                newNoteType={this.newNoteType}
                editingNoteId={this.editingNoteId}
                editingContent={this.editingContent}
                editingType={this.editingType}
                isEditingGcNote={this.isEditingGcNote}
                editingGcNoteContent={this.editingGcNoteContent}
                isSavingGcNote={this.isSavingGcNote}
                onSyncFromGeocaching={this.handleSyncFromGeocaching}
                onNewNoteContentChange={this.handleNewNoteContentChange}
                onNewNoteTypeChange={this.handleNewNoteTypeChange}
                onCreateNote={this.handleCreateNote}
                onStartEdit={this.handleStartEdit}
                onDeleteNote={this.handleDeleteNote}
                onExportNotes={this.handleExportNotes}
                onExportAllNotes={this.handleExportAllNotes}
                onImportNotes={this.handleImportNotes}
                onTogglePinNote={this.handleTogglePinNote}
                onSyncNoteToGeocaching={this.handleSyncNoteToGeocaching}
                onEditingContentChange={this.handleEditingContentChange}
                onEditingTypeChange={this.handleEditingTypeChange}
                onCancelEdit={this.handleCancelEdit}
                onSaveEdit={this.handleSaveEdit}
                onStartEditGcNote={this.handleStartEditGcNote}
                onCancelEditGcNote={this.handleCancelEditGcNote}
                onEditingGcNoteContentChange={this.handleEditingGcNoteContentChange}
                onSaveGcNote={this.handleSaveGcNote}
                onHypothesisStatus={this.handleHypothesisStatus}
                historyItems={this.historyItems}
                historyExpanded={this.historyExpanded}
                isLoadingHistory={this.isLoadingHistory}
                restoringHistoryId={this.restoringHistoryId}
                onToggleHistory={this.handleToggleHistory}
                onRestoreHistoryItem={this.handleRestoreHistoryItem}
                onCreateWaypointAtCoordinate={this.handleCreateWaypointAtCoordinate}
                onSetCorrectedCoordinates={this.handleSetCorrectedCoordinates}
                activeTab={this.activeTab}
                onTabChange={this.handleTabChange}
                globalNotes={this.globalNotes}
                isLoadingGlobal={this.isLoadingGlobal}
                onOpenGeocache={this.handleOpenGeocache}
                onGlobalCreateWaypoint={this.handleGlobalCreateWaypoint}
                onGlobalSetCorrected={this.handleGlobalSetCorrected}
                onRefreshGlobal={this.handleRefreshGlobal}
            />
        );
    }

    // --- SearchableWidget implementation ---

    getSearchableContent(): SearchableContent[] {
        const contents: SearchableContent[] = [];

        // Note personnelle GC.com (section lecture seule uniquement — pas en mode édition).
        if (!this.isEditingGcNote && this.gcPersonalNote && this.gcPersonalNote.trim().length > 0) {
            const gcEl = this.node.querySelector<HTMLElement>('[data-gc-note="true"]');
            contents.push({
                id: 'gc-personal-note',
                text: this.gcPersonalNote,
                element: gcEl || undefined
            });
        }

        // Notes applicatives (contenu uniquement, pas en mode édition).
        for (const note of this.notes) {
            if (this.editingNoteId === note.id) {
                continue; // En cours d'édition : le contenu change, on skip.
            }
            const noteEl = this.node.querySelector<HTMLElement>(`[data-note-id="${note.id}"]`);
            contents.push({
                id: `note-${note.id}`,
                text: note.content || '',
                element: noteEl || undefined
            });
        }

        return contents;
    }

    revealMatch(match: SearchMatch): void {
        this.clearSearchHighlights();
        const target = this.findSearchableElement(match.contentId);
        if (!target) {
            return;
        }
        target.scrollIntoView({ behavior: 'smooth', block: 'center' });
        target.classList.add('geoapp-search-active');
        target.style.transition = 'outline 0.2s ease';
        target.style.outline = '2px solid var(--theia-search-findMatch, #ffd700)';
        target.style.outlineOffset = '2px';
    }

    clearSearchHighlights(): void {
        const highlighted = this.node.querySelectorAll('.geoapp-search-active');
        highlighted.forEach(el => {
            el.classList.remove('geoapp-search-active');
            el.removeAttribute('style');
        });
    }

    protected findSearchableElement(contentId: string): HTMLElement | null {
        if (contentId === 'gc-personal-note') {
            return this.node.querySelector<HTMLElement>('[data-gc-note="true"]');
        }
        if (contentId.startsWith('note-')) {
            const noteId = contentId.slice(5);
            return this.node.querySelector<HTMLElement>(`[data-note-id="${noteId}"]`);
        }
        return null;
    }
}
