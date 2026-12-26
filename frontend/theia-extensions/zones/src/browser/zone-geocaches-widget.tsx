import * as React from 'react';
import { injectable, inject } from '@theia/core/shared/inversify';
import { ReactWidget } from '@theia/core/lib/browser/widgets/react-widget';
import { ApplicationShell, StatefulWidget, StorageService, WidgetManager, ConfirmDialog, Dialog } from '@theia/core/lib/browser';
import { MessageService, Progress } from '@theia/core';
import { QuickInputService, QuickPickValue } from '@theia/core/lib/common/quick-pick-service';
import { ProgressService } from '@theia/core/lib/common/progress-service';
import { PreferenceChange, PreferenceService } from '@theia/core/lib/common/preferences/preference-service';
import { PreferenceScope } from '@theia/core/lib/common/preferences/preference-scope';
import {
    DEFAULT_GEOCACHES_TABLE_VISIBLE_COLUMNS,
    GeocachesTable,
    Geocache,
    GeocachesTableColumnId,
    normalizeGeocachesTableVisibleColumnIds,
} from './geocaches-table';
import { ImportGpxDialog } from './import-gpx-dialog';
import { ImportBookmarkListDialog } from './import-bookmark-list-dialog';
import { ImportStreamResult, consumeImportStream } from './import-stream';
import { activities } from './activity-store';
import { ImportPocketQueryDialog } from './import-pocket-query-dialog';
import { ImportProgressCallback } from './import-dialog-shell';
import { MoveGeocacheDialog } from './move-geocache-dialog';
import { MapWidgetFactory } from './map/map-widget-factory';
import type { MapWidget } from './map/map-widget';
import type { MapGeocache } from './map/map-layer-manager';
import { MapService, ListSelectionRequest } from './map/map-service';
import { MAP_OPENING_CHANGED_EVENT, MapOpening, readMapOpening, setMapOpening, shouldOpenContextMap } from './map/map-auto-open';
import { GeocacheTabsManager } from './geocache-tabs-manager';
import { FriendsService } from './friends-service';
import type { FriendFindsProgress, FriendZoneScanEntry, FriendScanStreamEvent, GeocachingFriend } from './friends-types';
import { GeocachesService } from './geocaches-service';
import { ZonesService, ZoneDto } from './zones-service';
import { GeoAppWidgetEventsService, OpenImportDialogRequest } from './geoapp-widget-events-service';
import { BackendApiClient, getErrorMessage } from './backend-api-client';
import { recordVisit } from './dashboard-history';
import { ZoneGeocachesView } from './zone-geocaches-view';
import { ImportAroundCenter, ImportAroundRequest } from './import-around-dialog';
import { ImportAroundService } from './import-around-service';
import { OutingAnalysisController } from './outing-analysis-controller';
import { OutingPlanService } from './outing-plan-service';
import { OutingPlanCacheFlags } from './outing-plan-types';
import type { SortingState } from '@tanstack/react-table';
import { loadGeocacheSorting, saveGeocacheSorting } from './geocache-table-sorting-store';
import { DistanceOrigin, loadDistanceOrigin, saveDistanceOrigin } from './geocache-distance-origin-store';
import {
    FriendAnalysisSummary,
    FriendFilter,
    FriendOuting,
    ZoneOutings,
    createFriendOuting,
    deactivateZoneOutings,
    findZoneOuting,
    nextOutingName,
    outingScopeGcCodes,
    removeZoneOuting,
    updateFriendOuting,
    upsertZoneOuting,
} from './friend-outing-state';
import { clearZoneOutings, loadZoneOutings, saveZoneOutings } from './friend-outing-store';
import { outingMatrixCsv } from './friend-outing-export';
import { findFriendGroup, FriendGroup, removeFriendGroup, upsertFriendGroup } from './friend-groups-state';
import { loadFriendGroups, saveFriendGroups } from './friend-groups-store';

interface SerializedZoneGeocachesState {
    zoneId: number;
    zoneName?: string;
    lastAccessTimestamp?: number;
}


type GeocacheDetailsResponse = Geocache & {
    description_raw?: string;
    hints?: string;
    placed_at?: string;
    type?: string;
};

type WizardPick<T> = QuickPickValue<T>;

/** Réponse de `POST /api/geocaches/add` (voir `add_geocache` côté Flask). */
type AddGeocacheResponse = {
    id?: number;
    gc_code?: string;
    name?: string;
};

/** Valeurs de `geoApp.zones.import.openDetailsMode`. */
type ImportOpenDetailsMode = 'open-and-focus' | 'open-in-background' | 'none';

@injectable()
export class ZoneGeocachesWidget extends ReactWidget implements StatefulWidget {
    static readonly ID = 'zone.geocaches.widget';

    protected zoneId?: number;
    protected zoneName?: string;
    /** Zone dont `rows` reflète le contenu : les compteurs d'état s'y limitent. */
    protected loadedZoneId?: number;
    protected rows: Geocache[] = [];
    protected loading = false;
    /**
     * Géocaches cochées dans le tableau. Miroir de l'état interne du tableau,
     * tenu à jour par `handleSelectionChange` ; sert de base aux modifications
     * demandées depuis la carte.
     */
    protected selectedGeocacheIds: number[] = [];
    protected zones: Array<{ id: number; name: string }> = [];
    /**
     * Zones du dossier affiché, quand `zoneId` désigne un dossier (`undefined`
     * pour une zone ordinaire). Un dossier ne porte aucune géocache en propre :
     * les imports vont dans `importZoneId`, l'une de ces zones.
     */
    protected folderZones?: Array<{ id: number; name: string }>;
    protected importZoneId?: number;
    /** Résolue quand `zones` et `folderZones` sont connus pour la zone affichée. */
    private zonesLoaded: Promise<void> = Promise.resolve();
    protected showImportDialog = false;
    protected showBookmarkListDialog = false;
    protected showPocketQueryDialog = false;
    protected isImporting = false;
    /** Vrai pendant l'import d'une géocache par son code GC (formulaire du bandeau). */
    protected isAddingGeocache = false;
    /** Vrai pendant la génération puis le téléchargement d'un export GPX. */
    protected exportingGpx = false;
    protected analyzingWithAi = false;
    protected importAbortController?: AbortController;
    protected copySelectedDialog: { geocacheIds: number[] } | null = null;
    protected moveSelectedDialog: { geocacheIds: number[] } | null = null;
    protected importAroundDialogOpen = false;
    protected importAroundDialogInitialCenter?: ImportAroundCenter;
    protected tableVisibleColumnIds: GeocachesTableColumnId[] = [...DEFAULT_GEOCACHES_TABLE_VISIBLE_COLUMNS];
    /** Tri du tableau, propre à la zone affichée : persisté dans `StorageService`. */
    protected tableSorting: SortingState = [];
    /** Requête de filtre IA à appliquer au champ de recherche de la table (§26). */
    protected appliedSearchQuery?: { value: string; seq: number };
    private appliedSearchQuerySeq = 0;
    /** Origine des distances de la zone courante (colonne « Distance », filtre `@distance:`). */
    protected distanceOrigin: DistanceOrigin | undefined;

    /**
     * Suppressions en attente d'undo : les lignes restent dans le tableau,
     * estompées, jusqu'à l'échéance du délai — le DELETE part alors seulement.
     */
    protected pendingDeleteIds = new Set<number>();
    protected pendingDeleteTimer?: number;
    /** Lot courant : un toast d'un lot déjà exécuté ne doit rien annuler. */
    private pendingDeleteBatch = 0;
    /** Toast d'undo du lot courant, et le décompte qui anime sa barre. */
    private pendingDeleteProgress?: Progress;
    private pendingDeleteCountdown?: number;
    /** « Qui a trouvé quoi » dans cette zone : code GC -> pseudos d'amis. */
    protected friendFinds: Record<string, string[]> = {};
    /** Signaux de la dernière analyse IA, par code GC : alimente la colonne « Sortie ». */
    protected outingFlags: Record<string, OutingPlanCacheFlags> = {};
    protected friendFindsProgress: FriendFindsProgress | null = null;
    /** AbortController pour interrompre l'analyse streaming en cours. */
    protected analyzeAbortController?: AbortController;
    /** Résumé persistant de la dernière analyse terminée (pas un toast éphémère). */
    protected lastAnalysisSummary: FriendAnalysisSummary | null = null;
    /** État des scans par ami sur cette zone (vérifié le…, obsolète…). */
    protected friendScans: FriendZoneScanEntry[] = [];
    /**
     * Liste d'amis du compte (avatars, pseudos), pour le panneau de sortie.
     *
     * Chargée seulement à l'entrée en mode sortie : `/api/friends` interroge
     * geocaching.com, une zone ouverte sans intention de sortie n'a aucune raison
     * de payer cette requête. Le `FriendsService` mutualise ensuite le résultat
     * avec les autres widgets.
     */
    protected accountFriends: GeocachingFriend[] = [];
    protected friendsListLoading = false;
    protected friendsListError: string | null = null;
    /** Groupes d'amis enregistrés (globaux, chargés à l'entrée en mode sortie). */
    protected friendGroups: FriendGroup[] = [];
    /**
     * Mode « sortie entre amis » : `null` hors sortie, sinon la sortie en cours
     * (zone, amis emmenés, périmètre de caches). C'est la source de vérité unique —
     * toute l'UI amis (panneau latéral, bandeau de mode, colonne « 👥 », code
     * couleur des lignes) n'est visible que quand elle n'est pas nulle.
     */
    protected outing: FriendOuting | null = null;
    /**
     * Toutes les sorties nommées de la zone (plus celle active). Chargé avec la
     * zone même hors mode sortie : reprendre une préparation ne doit pas
     * nécessiter de recréer une sortie pour la retrouver.
     */
    protected zoneOutings: ZoneOutings | null = null;
    /**
     * Les amis de la sortie sous forme de Set. Champ et non getter : la table
     * mémoïse sur l'identité de ce Set, un nouveau à chaque rendu invaliderait le
     * calcul des couleurs de lignes à chaque frappe dans le filtre.
     */
    protected activeFriendsSet: Set<string> = new Set();
    /** Filtre de table : sous-état du mode sortie, levé en sortant. */
    protected friendFilter: FriendFilter = 'none';
    /** Bandeau « Sortie en cours restaurée » : vrai jusqu'à ce que l'utilisateur le ferme. */
    protected outingRestored: boolean = false;

    /** Vrai quand une sortie est en cours sur la zone affichée. */
    protected get outingMode(): boolean {
        return this.outing !== null;
    }
    /** Amis de la sortie (vide hors sortie). */
    protected get activeFriends(): Set<string> {
        return this.activeFriendsSet;
    }
    // Le filtre, les compteurs de scans et la liste des pseudos ne sont plus
    // dérivés ici : le panneau de sortie les reconstruit à partir de `friendFinds`,
    // `friendScans` et `accountFriends`, en les restreignant au périmètre.

    protected interactionTimerId: number | undefined;
    /** Timer du debounce de `reloadRows` déclenché par `onDidChangeGeocache`. */
    private reloadRowsDebounceTimer: number | undefined;
    private lastAccessTimestamp: number = Date.now();
    private readonly tableVisibleColumnsPreferenceKey = 'geoApp.geocaches.table.visibleColumns';
    private readonly preferenceChangeDisposable: { dispose: () => void };
    /** Vrai pendant que CE widget émet requestZonesRefresh, pour ignorer son propre événement. */
    private selfTriggeringZonesRefresh = false;

    protected readonly handleGeocacheLogSubmitted = (event: CustomEvent<{ geocacheId: number; found?: boolean; logDate?: string }>): void => {
        const detail = event?.detail;
        const geocacheId = detail?.geocacheId;
        const found = detail?.found;
        if (typeof geocacheId !== 'number' || found !== true) {
            return;
        }
        if (!this.rows || this.rows.length === 0) {
            return;
        }
        const idx = this.rows.findIndex(r => r.id === geocacheId);
        if (idx < 0) {
            return;
        }
        const current = this.rows[idx];
        if (current?.found === true && current?.found_date === detail?.logDate) {
            return;
        }
        const next = { ...current, found: true, found_date: detail?.logDate ?? current.found_date };
        this.rows = [...this.rows.slice(0, idx), next, ...this.rows.slice(idx + 1)];
        this.update();
    };

    protected openLogEditorForSelected = (ids: number[]): void => {
        if (!ids || ids.length === 0) {
            this.messages.warn('Aucune géocache sélectionnée');
            return;
        }
        if (typeof window === 'undefined') {
            return;
        }
        window.dispatchEvent(new CustomEvent('open-geocache-log-editor', {
            detail: {
                geocacheIds: ids,
                title: ids.length === 1 ? 'Log - 1 géocache' : `Log - ${ids.length} géocaches`,
            }
        }));
    };

    constructor(
        @inject(MessageService) protected readonly messages: MessageService,
        @inject(ApplicationShell) protected readonly shell: ApplicationShell,
        @inject(WidgetManager) protected readonly widgetManager: WidgetManager,
        @inject(MapWidgetFactory) protected readonly mapWidgetFactory: MapWidgetFactory,
        @inject(GeocacheTabsManager) protected readonly geocacheTabsManager: GeocacheTabsManager,
        @inject(PreferenceService) protected readonly preferenceService: PreferenceService,
        @inject(QuickInputService) protected readonly quickInputService: QuickInputService,
        @inject(ProgressService) protected readonly progressService: ProgressService,
        @inject(GeocachesService) protected readonly geocachesService: GeocachesService,
        @inject(FriendsService) protected readonly friendsService: FriendsService,
        @inject(ImportAroundService) protected readonly importAroundService: ImportAroundService,
        @inject(ZonesService) protected readonly zonesService: ZonesService,
        @inject(GeoAppWidgetEventsService) protected readonly widgetEventsService: GeoAppWidgetEventsService,
        @inject(MapService) protected readonly mapService: MapService,
        @inject(OutingAnalysisController) protected readonly outingAnalysisController: OutingAnalysisController,
        @inject(OutingPlanService) protected readonly outingPlanService: OutingPlanService,
        @inject(StorageService) protected readonly storageService: StorageService,
        @inject(BackendApiClient) protected readonly apiClient: BackendApiClient,
    ) {
        super();
        this.id = ZoneGeocachesWidget.ID;
        this.title.label = 'Géocaches';
        this.title.caption = 'Géocaches';
        this.title.closable = true;
        this.title.iconClass = 'fa fa-table';
        this.addClass('theia-zone-geocaches-widget');
        this.tableVisibleColumnIds = this.readTableVisibleColumnIds();
        this.preferenceChangeDisposable = this.preferenceService.onPreferenceChanged(event => this.handlePreferenceChanged(event));

        // Sélection demandée depuis la carte de la zone (Ctrl+clic, menu contextuel).
        this.toDispose.push(
            this.mapService.onDidRequestListSelection(request => this.handleMapListSelectionRequest(request))
        );

        // Bandeau « hors ligne » du panneau de sortie : suit la joignabilité
        // du backend détectée par le client API partagé.
        this.toDispose.push(
            this.apiClient.onDidChangeConnectivity(() => this.update())
        );

        // La liste d'amis est partagée via FriendsService : quand elle est
        // (re)chargée ailleurs — widget « Amis », changement de compte — le
        // panneau de sortie doit suivre, au lieu de garder les pseudos de
        // l'ancienne liste jusqu'au prochain chargement forcé.
        this.toDispose.push(
            this.friendsService.onDidChangeFriends(friends => {
                this.accountFriends = friends;
                this.friendsListError = null;
                this.update();
            })
        );

        // Une analyse de sortie qui vient d'être capturée doit se voir dans la colonne
        // « Sortie » sans recharger la zone : c'est l'instant où l'utilisateur regarde
        // justement cette liste.
        this.toDispose.push(
            this.outingPlanService.onDidChangePlans(() => { void this.loadOutingFlags(); })
        );

        // Recharger la liste des zones cibles (copy/move) quand le tree widget
        // signale qu'une zone a été créée, supprimée, renommée ou fusionnée.
        this.toDispose.push(
            this.widgetEventsService.onDidChangeZoneList(() => { void this.reloadZonesList(); })
        );

        // Réglage local « ouverture des cartes » : partagé entre les onglets de
        // zone via un événement fenêtre, relu ici pour mettre à jour l'en-tête.
        {
            const onMapOpeningChanged = (): void => {
                this.mapOpening = readMapOpening();
                this.update();
            };
            window.addEventListener(MAP_OPENING_CHANGED_EVENT, onMapOpeningChanged);
            this.toDispose.push({ dispose: () => window.removeEventListener(MAP_OPENING_CHANGED_EVENT, onMapOpeningChanged) });
        }

        // Réactivité externe : rafraîchir les lignes du tableau quand une action
        // a lieu ailleurs (autre onglet de zone, suppression depuis l'arbre,
        // outils de l'assistant…). Le garde évite un double rechargement quand
        // c'est CE widget qui a émis l'événement (il fait déjà un load() complet).
        this.toDispose.push(
            this.widgetEventsService.onDidRequestZonesRefresh(() => {
                if (this.selfTriggeringZonesRefresh) {
                    return;
                }
                void this.reloadRows();
            })
        );

        // Réactivité aux édits faits depuis la page de détails (waypoint, coords
        // corrigées, statut de résolution…) ou à un log envoyé depuis l'éditeur :
        // ne recharger que si la cache concernée est présente dans ce tableau.
        // Le debounce fusionne les événements d'un envoi en lot (un log par cache)
        // en un seul rechargement des lignes.
        this.toDispose.push(
            this.widgetEventsService.onDidChangeGeocache(event => {
                if (this.rows.some(row => row.id === event.geocacheId)) {
                    this.scheduleReloadRows();
                }
            })
        );

        // §26 : un tool IA (aide_set_table_filter) pilote le filtre/tri de la
        // table. Sans zoneId explicite, seule la table de la zone active ou
        // visible applique la requête — évite de filtrer un onglet en arrière-plan.
        this.toDispose.push(
            this.widgetEventsService.onDidRequestTableFilter(request => {
                if (request.zoneId !== undefined && request.zoneId !== this.zoneId) {
                    return;
                }
                if (request.zoneId === undefined && !this.isVisible) {
                    return;
                }
                if (request.searchQuery !== undefined) {
                    this.appliedSearchQuery = { value: request.searchQuery, seq: ++this.appliedSearchQuerySeq };
                }
                if (request.sortBy) {
                    this.handleTableSortingChange([{ id: request.sortBy, desc: Boolean(request.sortDesc) }]);
                }
                this.update();
            })
        );

        // §26 : un tool IA (aide_import_gpx sans file_path…) demande l'ouverture
        // d'un dialogue d'import. Même discipline de ciblage que le filtre de
        // table : zoneId précis, sinon seule la table visible répond.
        this.toDispose.push(
            this.widgetEventsService.onDidRequestOpenImportDialog(request => {
                void this.handleOpenImportDialogRequest(request);
            })
        );

        // Les tools IA peuvent écrire les sorties/groupes pendant que la zone
        // est ouverte : sans relecture, le prochain persist du widget
        // écraserait leur écriture.
        this.toDispose.push(
            this.widgetEventsService.onDidChangeFriendOutings(zoneId => {
                void this.reloadOutingsFromStorage(zoneId);
            })
        );
        this.toDispose.push(
            this.widgetEventsService.onDidChangeFriendGroups(() => {
                void this.loadFriendGroups();
            })
        );

        // Idem pour l'origine des distances et le tri persisté : les tools IA
        // écrivent le stockage puis notifient ; les restore portent la garde
        // `zoneId` donc les autres onglets ignorent l'événement.
        this.toDispose.push(
            this.widgetEventsService.onDidChangeDistanceOrigin(zoneId => {
                void this.restoreDistanceOrigin(zoneId);
            })
        );
        this.toDispose.push(
            this.widgetEventsService.onDidChangeGeocacheSorting(zoneId => {
                void this.restoreTableSorting(zoneId);
            })
        );

        // Écouter les événements personnalisés pour ouvrir l'onglet
        this.setupEventListeners();

    }

    protected getBackendBaseUrl(): string {
        const value = String(this.preferenceService.get('geoApp.backend.apiBaseUrl', 'http://localhost:8000') || 'http://localhost:8000');
        return value.replace(/\/+$/, '');
    }

    private readTableVisibleColumnIds(): GeocachesTableColumnId[] {
        const raw = this.preferenceService.get<unknown>(
            this.tableVisibleColumnsPreferenceKey,
            DEFAULT_GEOCACHES_TABLE_VISIBLE_COLUMNS
        );
        return normalizeGeocachesTableVisibleColumnIds(raw);
    }

    private handlePreferenceChanged(event: PreferenceChange): void {
        if (event.preferenceName === 'geoApp.backend.apiBaseUrl') {
            this.update();
            return;
        }
        if (event.preferenceName !== this.tableVisibleColumnsPreferenceKey) {
            return;
        }
        this.tableVisibleColumnIds = this.readTableVisibleColumnIds();
        this.update();
    }

    protected readonly handleTableVisibleColumnIdsChange = (columnIds: GeocachesTableColumnId[]): void => {
        const normalized = normalizeGeocachesTableVisibleColumnIds(columnIds);
        this.tableVisibleColumnIds = normalized;
        this.update();
        void this.preferenceService.set(this.tableVisibleColumnsPreferenceKey, normalized, PreferenceScope.User);
    };

    /**
     * Tri du tableau : appliqué tout de suite à l'affichage puis persisté pour
     * la zone courante — chaque zone retrouve son propre tri à la réouverture.
     */
    protected readonly handleTableSortingChange = (sorting: SortingState): void => {
        this.tableSorting = sorting;
        this.update();
        if (this.zoneId !== undefined) {
            void saveGeocacheSorting(this.storageService, this.zoneId, sorting);
        }
    };

    /**
     * Recharge le tri de la zone affichée. Garde sur `zoneId` : la lecture peut
     * se résoudre après un nouveau changement de zone.
     */
    protected async restoreTableSorting(zoneId: number): Promise<void> {
        const stored = await loadGeocacheSorting(this.storageService, zoneId);
        if (this.zoneId !== zoneId) {
            return;
        }
        this.tableSorting = stored;
        this.update();
    }

    /** La géocache devient l'origine des distances de la zone — persistée. */
    protected readonly handleSetDistanceOrigin = (geocache: Geocache): void => {
        if (geocache.latitude == null || geocache.longitude == null) {
            return;
        }
        this.distanceOrigin = { lat: geocache.latitude, lon: geocache.longitude, label: geocache.gc_code };
        this.update();
        if (this.zoneId !== undefined) {
            void saveDistanceOrigin(this.storageService, this.zoneId, this.distanceOrigin);
        }
    };

    protected readonly handleClearDistanceOrigin = (): void => {
        this.distanceOrigin = undefined;
        this.update();
        if (this.zoneId !== undefined) {
            void saveDistanceOrigin(this.storageService, this.zoneId, undefined);
        }
    };

    /**
     * Recharge l'origine des distances de la zone affichée. Garde sur `zoneId`,
     * comme `restoreTableSorting` : la lecture peut se résoudre après un nouveau
     * changement de zone.
     */
    protected async restoreDistanceOrigin(zoneId: number): Promise<void> {
        const stored = await loadDistanceOrigin(this.storageService, zoneId);
        if (this.zoneId !== zoneId) {
            return;
        }
        this.distanceOrigin = stored;
        this.update();
    }

    protected onAfterAttach(msg: any): void {
        super.onAfterAttach(msg);
        this.addInteractionListeners();
        this.setupMinOpenTimeTimer();
    }

    protected onBeforeDetach(msg: any): void {
        this.removeInteractionListeners();
        super.onBeforeDetach(msg);
    }

    dispose(): void {
        this.preferenceChangeDisposable.dispose();
        if (this.reloadRowsDebounceTimer !== undefined) {
            window.clearTimeout(this.reloadRowsDebounceTimer);
            this.reloadRowsDebounceTimer = undefined;
        }
        // Une suppression confirmée ne se perd pas avec le widget : on l'exécute
        // plutôt que d'attendre une échéance qui ne viendra plus.
        void this.commitPendingDeletes();
        super.dispose();
    }

    protected addInteractionListeners(): void {
        if (typeof window === 'undefined') {
            return;
        }
        this.node.addEventListener('click', this.handleContentClick, true);
        this.node.addEventListener('scroll', this.handleContentScroll, true);
        window.addEventListener('geoapp-geocache-log-submitted', this.handleGeocacheLogSubmitted as EventListener);
    }

    protected removeInteractionListeners(): void {
        if (typeof window === 'undefined') {
            return;
        }
        this.node.removeEventListener('click', this.handleContentClick, true);
        this.node.removeEventListener('scroll', this.handleContentScroll, true);
        window.removeEventListener('geoapp-geocache-log-submitted', this.handleGeocacheLogSubmitted as EventListener);
        this.clearMinOpenTimeTimer();
    }

    protected readonly handleContentClick = (): void => {
        this.emitInteraction('click');
    };

    protected readonly handleContentScroll = (): void => {
        this.emitInteraction('scroll');
    };

    protected emitInteraction(type: 'click' | 'scroll' | 'min-open-time'): void {
        if (typeof window === 'undefined') {
            return;
        }
        window.dispatchEvent(new CustomEvent('geoapp-zone-tab-interaction', {
            detail: {
                widgetId: this.id,
                type
            }
        }));
    }

    protected setupMinOpenTimeTimer(): void {
        this.clearMinOpenTimeTimer();

        if (typeof window === 'undefined') {
            return;
        }

        const enabled = this.preferenceService.get('geoApp.ui.tabs.smartReplace.interaction.minOpenTimeEnabled', true) as boolean;
        if (!enabled) {
            return;
        }

        const timeoutSeconds = this.preferenceService.get('geoApp.ui.tabs.smartReplaceTimeout', 30) as number;
        if (!timeoutSeconds || timeoutSeconds <= 0) {
            return;
        }

        this.interactionTimerId = window.setTimeout(() => {
            this.emitInteraction('min-open-time');
        }, timeoutSeconds * 1000);
    }

    protected clearMinOpenTimeTimer(): void {
        if (typeof window === 'undefined') {
            return;
        }
        if (this.interactionTimerId !== undefined) {
            window.clearTimeout(this.interactionTimerId);
            this.interactionTimerId = undefined;
        }
    }

    private extractGcCode(raw: string | null | undefined): string | undefined {
        const value = (raw || '').trim();
        if (!value) {
            return undefined;
        }
        const match = value.match(/(GC[0-9A-Z]+)/i);
        return match ? match[1].toUpperCase() : undefined;
    }

    /**
     * Mode d'ouverture de la fiche après import d'une géocache par son code GC.
     * Une valeur inconnue retombe sur le défaut du schéma.
     */
    private getImportOpenDetailsMode(): ImportOpenDetailsMode {
        const raw = this.preferenceService.get('geoApp.zones.import.openDetailsMode', 'open-and-focus') as string;
        if (raw === 'open-and-focus' || raw === 'open-in-background' || raw === 'none') {
            return raw;
        }
        return 'open-and-focus';
    }

    protected async handleAddGeocacheSubmit(event: React.FormEvent<HTMLFormElement>): Promise<void> {
        event.preventDefault();

        // Entrée dans le champ soumet le formulaire même si le bouton est
        // désactivé : le garde-fou contre le double import doit vivre ici.
        if (this.isAddingGeocache) {
            return;
        }

        const form = event.currentTarget;
        const formData = new FormData(form);
        const gcCode = this.extractGcCode(formData.get('gc_code') as string);
        if (!gcCode) {
            this.messages.warn('Code GC invalide');
            return;
        }
        const targetZoneId = await this.resolveWriteZoneId();
        if (targetZoneId === undefined) {
            return;
        }

        this.isAddingGeocache = true;
        this.update();
        try {
            const imported = await this.geocachesService.addToZone<AddGeocacheResponse>(targetZoneId, gcCode);
            form.reset();
            await this.refreshZoneData();
            this.messages.info(`Géocache ${gcCode} importée`);

            // L'ouverture vient après le rafraîchissement et le message : une erreur
            // d'ouverture d'onglet ne doit pas faire passer l'import pour un échec.
            const mode = this.getImportOpenDetailsMode();
            if (mode !== 'none' && imported && typeof imported.id === 'number') {
                try {
                    await this.geocacheTabsManager.openGeocacheDetails({
                        geocacheId: imported.id,
                        name: imported.name ?? gcCode,
                        activate: mode === 'open-and-focus'
                    });
                } catch (openError) {
                    console.error('Failed to open GeocacheDetailsWidget after import', openError);
                }
            }
        } catch (error) {
            console.error('Import geocache error', error);
            this.messages.error(getErrorMessage(error, 'Erreur lors de l import de la geocache'));
        } finally {
            this.isAddingGeocache = false;
            this.update();
        }
    }

    /**
     * Ouvre le dialogue d'import demandé par un tool IA. `zonesLoaded` est
     * attendu : un widget fraîchement ouvert ne connaît pas encore ses
     * `folderZones`, le ciblage d'une zone membre de dossier en dépend.
     */
    protected async handleOpenImportDialogRequest(request: OpenImportDialogRequest): Promise<void> {
        await this.zonesLoaded;
        if (request.zoneId === undefined) {
            if (!this.isVisible) {
                return;
            }
        } else if (request.zoneId !== this.zoneId) {
            // Un dossier reçoit les imports dans une de ses zones membres :
            // le sélecteur « Importer dans » pointe sur la zone demandée.
            if (this.folderZones?.some(zone => zone.id === request.zoneId)) {
                this.importZoneId = request.zoneId;
            } else {
                return;
            }
        }
        // La dialog vit dans l'onglet de la zone : le montrer, sinon
        // l'utilisateur ne voit pas ce que le tool vient d'ouvrir.
        this.shell.activateWidget(this.id);
        if (request.kind === 'gpx') {
            this.openImportDialog();
        } else if (request.kind === 'bookmark_list') {
            this.openBookmarkListDialog();
        } else {
            this.openPocketQueryDialog();
        }
    }

    protected openImportDialog(): void {
        this.showImportDialog = true;
        this.update();
    }

    protected closeImportDialog(): void {
        this.showImportDialog = false;
        this.update();
    }

    protected openBookmarkListDialog(): void {
        this.showBookmarkListDialog = true;
        this.update();
    }

    protected closeBookmarkListDialog(): void {
        this.showBookmarkListDialog = false;
        this.update();
    }

    protected openPocketQueryDialog(): void {
        this.showPocketQueryDialog = true;
        this.update();
    }

    protected closePocketQueryDialog(): void {
        this.showPocketQueryDialog = false;
        this.update();
    }

    private async refreshZoneData(): Promise<void> {
        // L'émission est synchrone : on protège l'envoi pour que le handler
        // onDidRequestZonesRefresh de CE widget ignore son propre événement
        // (sinon double rechargement, vu qu'on enchaîne sur un load() complet).
        this.selfTriggeringZonesRefresh = true;
        try {
            this.widgetEventsService.requestZonesRefresh();
        } finally {
            this.selfTriggeringZonesRefresh = false;
        }
        await this.load();
    }

    private isAlreadyExistsError(error: unknown): boolean {
        return /already exists|existe d[ée]jà/i.test(getErrorMessage(error, ''));
    }

    /**
     * Exécute `worker` sur chaque élément avec un pool de concurrence borné, au
     * lieu d'enchaîner les requêtes une par une (séquentiel = N allers-retours
     * réseau en série). L'ordre de traitement n'est pas garanti ; le `worker`
     * est responsable de sa propre gestion d'erreur (comptage par élément).
     */
    private async runWithConcurrency<T>(
        items: T[],
        worker: (item: T) => Promise<void>,
        concurrency: number = 6
    ): Promise<void> {
        let cursor = 0;
        const pump = async (): Promise<void> => {
            while (true) {
                const index = cursor++;
                if (index >= items.length) {
                    return;
                }
                await worker(items[index]);
            }
        };
        const size = Math.max(1, Math.min(concurrency, items.length));
        await Promise.all(Array.from({ length: size }, () => pump()));
    }

    /**
     * Variante de `runWithConcurrency` qui publie la progression dans le centre
     * de tâches (compteur « done/total »). Le `worker` gère sa propre erreur :
     * un élément en échec est tout de même compté comme traité.
     */
    private async runBulkWithProgress<T>(
        items: T[],
        worker: (item: T) => Promise<void>,
        options: { title: string; concurrency?: number; errorCount: () => number }
    ): Promise<void> {
        const total = items.length;
        const activity = activities.start(options.title, this.zoneName);
        let done = 0;
        activity.report(0, `0 / ${total}`);
        try {
            await this.runWithConcurrency(items, async item => {
                await worker(item);
                done++;
                activity.report(100 * done / total, `${done} / ${total}`);
            }, options.concurrency);
        } catch (e) {
            activity.finish('error', `${done} / ${total} traitées`);
            throw e;
        }
        const errors = options.errorCount();
        activity.finish(
            errors ? (errors === total ? 'error' : 'warning') : 'success',
            `${done} traitées · ${errors} en erreur`
        );
    }

    private consumeImportStream(
        response: Response,
        onProgress?: ImportProgressCallback
    ): Promise<ImportStreamResult> {
        return consumeImportStream(response, onProgress, message => this.messages.error(message));
    }

    protected async handleExportGpxSelected(geocacheIds: number[]): Promise<void> {
        if (!geocacheIds || geocacheIds.length === 0) {
            this.messages.warn('Aucune géocache sélectionnée');
            return;
        }
        if (this.exportingGpx) {
            // Un export est déjà en cours : on ignore le clic plutôt que de
            // lancer une seconde génération concurrente.
            return;
        }

        const count = geocacheIds.length;
        const plural = count > 1 ? 's' : '';
        const timestamp = new Date().toISOString().replace(/[:.]/g, '-');
        const safeZoneName = (this.zoneName || '')
            .replace(/[^A-Za-z0-9._-]+/g, '_')
            .replace(/^[_\-.]+|[_\-.]+$/g, '');
        const zoneSuffix = safeZoneName ? `_${safeZoneName}` : '';
        const filename = `geoapp${zoneSuffix}_geocaches_${timestamp}.gpx`;

        // La génération côté serveur peut durer plusieurs secondes sur une
        // grosse sélection : on affiche une notification de progression
        // annulable, en plus de l'état « en cours » du bouton de la barre
        // d'actions.
        const abortController = new AbortController();
        // showProgress est sur MessageService, pas sur ProgressService
        const progress = await this.messages.showProgress(
            {
                text: `Export GPX de ${count} géocache${plural}`,
                options: { cancelable: true, location: 'notification' }
            },
            () => abortController.abort()
        );
        progress.report({ message: 'Génération du fichier sur le serveur…' });

        this.exportingGpx = true;
        this.update();

        try {
            const res = await this.geocachesService.exportGpx(geocacheIds, filename, abortController.signal);

            // Parsing du Content-Disposition : on privilégie la forme
            // ``filename*=UTF-8''<name>`` (RFC 5987) à la forme legacy
            // ``filename="<name>"``, car c'est elle qui transporte les caractères
            // non-ASCII. Le backend sanitize en ASCII, mais on reste robuste.
            const contentDisposition = res.headers.get('Content-Disposition') || '';
            const starMatch = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(contentDisposition);
            const plainMatch = /filename\s*=\s*"?([^";]+)"?/i.exec(contentDisposition);
            const downloadName = decodeURIComponent((starMatch?.[1] || plainMatch?.[1] || '').trim()) || filename;

            const contentType = res.headers.get('Content-Type') || '';
            const isZip = contentType.includes('application/zip') || downloadName.toLowerCase().endsWith('.zip');

            progress.report({
                message: isZip
                    ? `Réception de l'archive ZIP ${downloadName}…`
                    : `Réception de ${downloadName}…`
            });

            const blob = await res.blob();
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = downloadName;
            document.body.appendChild(a);
            a.click();
            a.remove();
            window.URL.revokeObjectURL(url);

            // Le ZIP surprend l'utilisateur qui a demandé « un GPX » : le backend
            // n'y bascule que si la sélection a des waypoints additionnels, et il
            // y met alors exactement 2 fichiers (les caches + leurs waypoints).
            // On nomme donc explicitement le fichier obtenu et son contenu.
            this.messages.info(
                isZip
                    ? `Export GPX terminé : ${downloadName} — archive ZIP de 2 fichiers `
                        + `(${count} géocache${plural} + leurs waypoints additionnels), à décompresser avant import`
                    : `Export GPX terminé : ${downloadName} (${count} géocache${plural})`
            );
        } catch (e) {
            if ((e as Error)?.name === 'AbortError') {
                this.messages.warn('Export GPX annulé');
            } else {
                console.error('Export GPX error', e);
                this.messages.error(getErrorMessage(e, 'Erreur lors de l\'export GPX'));
            }
        } finally {
            progress.cancel();
            this.exportingGpx = false;
            this.update();
        }
    }

    /**
     * Analyse IA de la sélection : préparation de sortie.
     *
     * Toute la logique vit dans `OutingAnalysisController`, partagé avec le log-editor.
     * Le widget ne gère que son indicateur d'attente.
     */
    protected async handleAnalyzeWithAiSelected(geocacheIds: number[]): Promise<void> {
        if (this.analyzingWithAi) {
            // Une analyse est déjà en cours : on ignore le clic plutôt que d'en lancer
            // une seconde, qui viendrait écraser la première dans la même session.
            return;
        }

        this.analyzingWithAi = true;
        this.update();

        try {
            await this.outingAnalysisController.runInteractive(geocacheIds, {
                zoneName: this.zoneName,
            });
        } finally {
            this.analyzingWithAi = false;
            this.update();
        }
    }

    storeState(): object | undefined {
        if (!this.zoneId) {
            return undefined;
        }
        this.lastAccessTimestamp = Date.now();
        const state: SerializedZoneGeocachesState = {
            zoneId: this.zoneId,
            zoneName: this.zoneName,
            lastAccessTimestamp: this.lastAccessTimestamp
        };
        return state;
    }

    restoreState(oldState: object): void {
        const state = oldState as Partial<SerializedZoneGeocachesState> | undefined;
        if (!state || typeof state.zoneId !== 'number') {
            return;
        }
        if (state.lastAccessTimestamp && typeof state.lastAccessTimestamp === 'number') {
            this.lastAccessTimestamp = state.lastAccessTimestamp;
        }
        this.setZone({ zoneId: state.zoneId, zoneName: state.zoneName });
    }

    private setupEventListeners(): void {
        // Écouter l'événement personnalisé pour ouvrir l'onglet des géocaches de zone
        window.addEventListener('open-zone-geocaches', (event: any) => {
            const detail = event.detail;
            if (detail && detail.zoneId) {
                this.handleOpenZoneGeocaches(detail.zoneId, detail.zoneName);
            }
        });

        // Note : l'ouverture des détails via 'geoapp-open-geocache-details' est
        // désormais gérée globalement dans ZonesFrontendContribution (listener
        // actif même si ce widget n'est pas monté).

        // Note : l'import « autour de… » déclenché depuis le menu contextuel d'une
        // carte est géré par MapWidget lui-même, qui connaît la zone cible (ou
        // demande à l'utilisateur de la choisir pour une carte libre).
    }

    private async pickCenterType(): Promise<'point' | 'geocache' | 'gc_code' | undefined> {
        const picks: WizardPick<'point' | 'geocache' | 'gc_code'>[] = [
            {
                label: 'Autour d’un point (latitude/longitude)',
                value: 'point',
            },
            {
                label: 'Autour d’une géocache de la zone',
                value: 'geocache',
            },
            {
                label: 'Autour d’un GC code (geocaching.com)',
                value: 'gc_code',
            },
        ];

        const picked = await this.quickInputService.pick(
            picks,
            {
                title: 'Importer des géocaches autour…',
                placeHolder: 'Choisir le centre',
            }
        );
        return picked?.value;
    }

    private async pickLimit(defaultLimit: number = 50): Promise<number | undefined> {
        const picks: WizardPick<number | 'custom'>[] = [
            { label: '20', value: 20 },
            { label: '50', value: 50 },
            { label: '100', value: 100 },
            { label: '200', value: 200 },
            { label: '500', value: 500 },
            { label: 'Personnalisé…', value: 'custom' },
        ];

        const picked = await this.quickInputService.pick(picks, {
            title: 'Importer des géocaches autour…',
            placeHolder: 'Limite (nombre max de géocaches)',
        });

        if (!picked) {
            return undefined;
        }

        if (picked.value === 'custom') {
            const raw = await this.promptNumber('Limite (nombre max de géocaches)', {
                placeholder: String(defaultLimit),
                defaultValue: String(defaultLimit),
                integer: true,
            });
            if (raw === undefined) {
                return undefined;
            }
            return parseInt(raw.trim(), 10);
        }

        return picked.value;
    }

    private async promptNumber(label: string, options: { placeholder: string; defaultValue?: string; integer?: boolean; allowEmpty?: boolean }): Promise<string | undefined> {
        const validate = async (input: string): Promise<string | undefined> => {
            const value = (input ?? '').trim();
            if (!value) {
                return options.allowEmpty ? undefined : 'Valeur requise';
            }
            const parsed = options.integer ? parseInt(value, 10) : Number(value);
            if (!Number.isFinite(parsed)) {
                return 'Nombre invalide';
            }
            if (parsed <= 0) {
                return 'La valeur doit être > 0';
            }
            return undefined;
        };

        return this.quickInputService.input({
            title: 'Importer des géocaches autour…',
            prompt: label,
            placeHolder: options.placeholder,
            value: options.defaultValue,
            ignoreFocusLost: true,
            validateInput: validate,
        });
    }

    private async promptText(label: string, options: { placeholder: string; defaultValue?: string; allowEmpty?: boolean }): Promise<string | undefined> {
        const validate = async (input: string): Promise<string | undefined> => {
            const value = (input ?? '').trim();
            if (!value && !options.allowEmpty) {
                return 'Valeur requise';
            }
            return undefined;
        };

        return this.quickInputService.input({
            title: 'Importer des géocaches autour…',
            prompt: label,
            placeHolder: options.placeholder,
            value: options.defaultValue,
            ignoreFocusLost: true,
            validateInput: validate,
        });
    }

    private async pickGeocacheFromZone(): Promise<ImportAroundCenter | undefined> {
        const rows = (this.rows || []).slice();
        if (rows.length === 0) {
            this.messages.warn('Aucune géocache dans la zone pour servir de centre');
            return undefined;
        }

        const picks: WizardPick<Geocache>[] = rows.map(gc => ({
            label: `${gc.gc_code} - ${gc.name}`,
            value: gc,
        }));

        const picked = await this.quickInputService.pick(
            picks,
            {
                title: 'Importer des géocaches autour…',
                placeHolder: 'Choisir la géocache centre',
                matchOnDescription: true,
                matchOnDetail: true,
            }
        );

        if (!picked) {
            return undefined;
        }

        return {
            type: 'geocache_id',
            geocache_id: picked.value.id,
            gc_code: picked.value.gc_code,
            name: picked.value.name,
        };
    }

    private async buildImportAroundRequest(initialCenter?: ImportAroundCenter): Promise<{ center: ImportAroundCenter; limit: number; radius_km?: number } | undefined> {
        let center: ImportAroundCenter | undefined = initialCenter;
        if (!center) {
            const centerType = await this.pickCenterType();
            if (!centerType) {
                return undefined;
            }

            if (centerType === 'point') {
                const latRaw = await this.promptText('Latitude', { placeholder: '48.8566' });
                if (latRaw === undefined) {
                    return undefined;
                }
                const lonRaw = await this.promptText('Longitude', { placeholder: '2.3522' });
                if (lonRaw === undefined) {
                    return undefined;
                }
                const lat = Number((latRaw ?? '').trim());
                const lon = Number((lonRaw ?? '').trim());
                if (!Number.isFinite(lat) || !Number.isFinite(lon)) {
                    this.messages.error('Latitude/Longitude invalides');
                    return undefined;
                }
                center = { type: 'point', lat, lon };
            } else if (centerType === 'geocache') {
                center = await this.pickGeocacheFromZone();
                if (!center) {
                    return undefined;
                }
            } else {
                const codeRaw = await this.promptText('GC code', { placeholder: 'GC12345' });
                if (codeRaw === undefined) {
                    return undefined;
                }
                const gc_code = codeRaw.trim().toUpperCase();
                center = { type: 'gc_code', gc_code };
            }
        }

        const limit = await this.pickLimit(50);
        if (limit === undefined) {
            return undefined;
        }

        const radiusPicks: WizardPick<'none' | 'radius'>[] = [
            { label: 'Sans rayon (limite uniquement)', value: 'none' },
            { label: 'Avec rayon (km)', value: 'radius' },
        ];

        const radiusMode = await this.quickInputService.pick(
            radiusPicks,
            {
                title: 'Importer des géocaches autour…',
                placeHolder: 'Limiter la recherche par rayon ?'
            }
        );

        if (!radiusMode) {
            return undefined;
        }

        if (radiusMode.value === 'radius') {
            const radiusRaw = await this.promptNumber('Rayon (km)', {
                placeholder: '5',
                allowEmpty: false,
                integer: false,
            });
            if (radiusRaw === undefined) {
                return undefined;
            }
            const radius_km = Number(radiusRaw.trim());
            return { center, limit, radius_km };
        }

        return { center, limit };
    }

    private async runImportAroundWithProgress(
        request: ImportAroundRequest,
        onProgress?: (percentage: number, message: string) => void
    ): Promise<void> {
        const targetZoneId = await this.resolveWriteZoneId();
        if (targetZoneId === undefined) {
            return;
        }

        const controller = new AbortController();
        const activity = activities.start(
            'Import autour d’un point',
            this.zones.find(z => z.id === targetZoneId)?.name ?? this.zoneName,
            () => controller.abort()
        );
        let errorCount = 0;
        try {
            const summary = await this.importAroundService.run(targetZoneId, request, {
                onProgress: (percent, message) => {
                    activity.report(percent, message);
                    onProgress?.(percent, message);
                },
                onError: message => { errorCount++; this.messages.error(message); },
                signal: controller.signal,
            });

            activity.finish(errorCount ? 'warning' : 'success', summary || 'Import terminé');

            await this.refreshZoneData();
        } catch (e) {
            if ((e as any)?.name === 'AbortError') {
                activity.finish('cancelled', 'Import interrompu');
                return;
            }
            console.error('Import around error', e);
            activity.finish('error', 'Erreur lors de l’import autour');
            this.messages.error('Erreur lors de l\'import autour');
            throw e;
        }
    }

    private openImportAroundDialog(initialCenter?: ImportAroundCenter): void {
        this.importAroundDialogInitialCenter = initialCenter;
        this.importAroundDialogOpen = true;
        this.update();
    }

    private closeImportAroundDialog(): void {
        this.importAroundDialogOpen = false;
        this.importAroundDialogInitialCenter = undefined;
        this.update();
    }

    private async handleImportAroundDialogImport(
        request: ImportAroundRequest,
        onProgress?: (percentage: number, message: string) => void
    ): Promise<void> {
        this.isImporting = true;
        this.update();
        try {
            await this.runImportAroundWithProgress(request, onProgress);
            this.closeImportAroundDialog();
        } catch {
            // error already shown via messages service
        } finally {
            this.isImporting = false;
            this.update();
        }
    }

    private startImportAroundWizard(initialCenter?: ImportAroundCenter): void {
        this.openImportAroundDialog(initialCenter);
    }

    private async handleOpenZoneGeocaches(zoneId: number, zoneName?: string): Promise<void> {
        try {
            // Configurer le widget avec la zone
            this.setZone({ zoneId, zoneName });

            // Ajouter le widget à la zone principale s'il n'y est pas déjà
            if (!this.isAttached) {
                this.shell.addWidget(this, { area: 'main' });
            }

            // Activer le widget
            this.shell.activateWidget(this.id);

        } catch (error) {
            console.error('ZoneGeocachesWidget: Error opening widget:', error);
            this.messages.error('Erreur lors de l\'ouverture de l\'onglet géocaches');
        }
    }

    /** Configure le widget avec l'ID et le nom de la zone */
    /** État publié dans la barre d'état : compteurs masqués tant que `rows` n'est
     * pas la zone courante (chargement ou bascule en vol). */
    getZoneStatus(): { id: number; name: string; count?: number; selected: number } | undefined {
        if (this.zoneId === undefined) {
            return undefined;
        }
        return {
            id: this.zoneId,
            name: this.zoneName ?? `Zone ${this.zoneId}`,
            count: this.loadedZoneId === this.zoneId ? this.rows.length : undefined,
            selected: this.selectedGeocacheIds.length,
        };
    }

    protected notifyZoneStatusChanged(): void {
        window.dispatchEvent(new Event('geoapp-zone-status-changed'));
    }

    /**
     * Ouvre la carte de la zone (preset « Préparation de sortie » des espaces de
     * travail). Réutilise les lignes chargées ; renvoie la carte existante si
     * elle est déjà ouverte.
     */
    async openWorkspaceMap(): Promise<MapWidget | undefined> {
        if (!this.zoneId || !this.zoneName) {
            return undefined;
        }
        const existing = this.mapWidgetFactory.findMap(`geoapp-map-zone-${this.zoneId}`);
        if (existing) {
            return existing;
        }
        // Les lignes ne sont exploitables que pour la zone couramment chargée.
        if (this.loadedZoneId !== this.zoneId) {
            return undefined;
        }
        const geocaches = this.rows.filter(gc => gc.latitude != null && gc.longitude != null)
            .map(gc => this.toMapGeocache(gc));
        return this.mapWidgetFactory.openMapForZone(this.zoneId, this.zoneName, geocaches);
    }

    setZone(context: { zoneId: number; zoneName?: string }): void {
        // Une suppression en attente appartient à la zone qu'on quitte : elle
        // est confirmée, on l'exécute tout de suite plutôt que de la perdre.
        void this.commitPendingDeletes();
        if (this.zoneId !== context.zoneId) {
            this.folderZones = undefined;
            this.importZoneId = undefined;
        }
        this.zoneId = context.zoneId;
        this.zoneName = context.zoneName;
        if (this.loadedZoneId !== context.zoneId) {
            this.loadedZoneId = undefined;
        }
        this.lastAccessTimestamp = Date.now();
        this.notifyZoneStatusChanged();
        // Remplacement « intelligent » d'un onglet déjà visible : la visite est
        // enregistrée d'emblée (l'onglet n'aura plus d'onActivateRequest).
        if (this.isVisible) {
            recordVisit(this.apiClient.getBaseUrl(), {
                kind: 'zone',
                id: context.zoneId,
                name: context.zoneName ?? `Zone ${context.zoneId}`
            });
        }
        this.title.label = `Géocaches - ${this.zoneName ?? this.zoneId}`;
        // La sortie appartient à la zone : celle de la zone précédente ne survit pas
        // à l'affichage d'une autre — elle reste seulement dans le stockage.
        this.applyOuting(null);
        this.outingRestored = false;
        void this.restoreOuting(context.zoneId);
        // Le tri appartient à la zone : celui de la zone précédente est
        // remplacé par le tri enregistré de la nouvelle (ou par aucun tri).
        this.tableSorting = [];
        void this.restoreTableSorting(context.zoneId);
        // Même traitement pour l'origine des distances : propre à chaque zone.
        this.distanceOrigin = undefined;
        void this.restoreDistanceOrigin(context.zoneId);
        this.lastMapGeocacheRefs = undefined;
        this.filteredMapRows = undefined;
        this.update();
        // Charger une fois la liste des zones (cibles copy/move) ; ensuite tenue
        // à jour via onDidChangeZoneList. load() ne s'en occupe plus.
        this.zonesLoaded = this.reloadZonesList();
        this.load();
        this.setupMinOpenTimeTimer();
    }

    /**
     * Appelé quand le widget devient actif
     * Réactive automatiquement la carte correspondante
     */
    protected onActivateRequest(msg: any): void {
        super.onActivateRequest(msg);
        if (this.zoneId !== undefined) {
            recordVisit(this.apiClient.getBaseUrl(), {
                kind: 'zone',
                id: this.zoneId,
                name: this.zoneName ?? `Zone ${this.zoneId}`
            });
        }
        this.reactivateMap();
        this.notifyZoneStatusChanged();
    }

    /**
     * Appelé quand le widget va être fermé
     * Ferme automatiquement la carte correspondante
     */
    protected onCloseRequest(msg: any): void {
        // Fermer la carte de zone associée avant de fermer l'onglet
        this.closeAssociatedMap();

        // Appeler la méthode parente pour la fermeture normale
        super.onCloseRequest(msg);
    }

    /**
     * Ferme la carte associée à cette zone
     */
    private closeAssociatedMap(): void {
        if (this.zoneId && this.zoneName) {
            const existingMap = this.findZoneMapWidget();

            if (existingMap) {
                existingMap.close();
            }
        }
    }

    /**
     * Réactive la carte correspondante à cette zone
     */
    private reactivateMap(): void {
        
        // Si on a une zone chargée, réactiver sa carte
        if (this.zoneId && this.zoneName) {
            const mapId = `geoapp-map-zone-${this.zoneId}`;
            // Réactivation automatique limitée au panneau inférieur : si la
            // carte a été déplacée dans la zone principale, on ne reprend pas
            // le focus au tableau.
            const existingMap = this.shell.getWidgets('bottom').find(w => w.id === mapId);

            if (existingMap) {
                this.shell.activateWidget(mapId);
            }
        } else {
        }
    }

    /**
     * Convertit une géocache du tableau vers le format attendu par la carte.
     * À n'appeler que pour des géocaches dont latitude/longitude sont définies
     * (la carte exige des coordonnées numériques).
     */
    private toMapGeocache(gc: Geocache): MapGeocache {
        return {
            id: gc.id,
            gc_code: gc.gc_code,
            name: gc.name,
            cache_type: gc.cache_type,
            latitude: gc.latitude!,
            longitude: gc.longitude!,
            difficulty: gc.difficulty,
            terrain: gc.terrain,
            found: gc.found,
            is_corrected: gc.is_corrected,
            status: gc.status,
            solved: gc.solved,
            original_latitude: gc.original_latitude,
            original_longitude: gc.original_longitude,
            waypoints: gc.waypoints || []
        };
    }

    /**
     * Dernières lignes envoyées à la carte, par id. Trier ou rafraîchir un état
     * annexe (progression des scans d'amis…) réémet `filteredData` avec les
     * mêmes objets : sans ce diff, chaque émission reconstruirait tous les
     * marqueurs Leaflet pour un résultat identique.
     */
    private lastMapGeocacheRefs?: Map<number, Geocache>;
    /**
     * Dernières lignes filtrées du tableau, mémorisées même sans carte ouverte :
     * le bouton « Carte » explicite peut alors ouvrir la carte sur le bon
     * périmètre quand l'ouverture automatique est désactivée.
     */
    private filteredMapRows?: Geocache[];
    /** Réglage local « ouverture des cartes » (zone + fiche / zone / manuel). */
    private mapOpening: MapOpening = readMapOpening();

    protected handleFilteredDataChange(geocaches: Geocache[]): void {
        this.filteredMapRows = geocaches;
        const mapWidget = this.findZoneMapWidget();
        if (!mapWidget) { return; }
        const withCoords = geocaches.filter(gc => gc.latitude != null && gc.longitude != null);
        const previous = this.lastMapGeocacheRefs;
        if (previous
            && withCoords.length === previous.size
            && withCoords.every(gc => previous.get(gc.id) === gc)) {
            return;
        }
        this.lastMapGeocacheRefs = new Map(withCoords.map(gc => [gc.id, gc]));
        mapWidget.loadGeocaches(withCoords.map(gc => this.toMapGeocache(gc)));
    }

    /**
     * Répercute sur la carte les géocaches cochées dans le tableau (anneau noir
     * et pulsation à la sélection).
     *
     * Hors mode sortie, pas de `update()` : le tableau détient déjà cet état, le
     * re-rendre à chaque case cochée serait inutile. On mémorise seulement la
     * sélection pour pouvoir la modifier depuis la carte. En mode sortie, le
     * panneau latéral affiche cette sélection (« Remplacer par la sélection (N) »)
     * et ses boutons en dépendent : il faut alors bien redessiner.
     */
    protected handleSelectionChange(geocacheIds: number[]): void {
        this.selectedGeocacheIds = geocacheIds;
        this.notifyZoneStatusChanged();
        this.findZoneMapWidget()?.setSelectedGeocaches(geocacheIds);
        if (this.outingMode) {
            this.update();
        }
    }

    /**
     * Applique au tableau une sélection demandée depuis la carte de cette zone.
     * Le tableau renverra ensuite la sélection vers la carte via
     * `handleSelectionChange`, ce qui met l'anneau à jour.
     */
    protected handleMapListSelectionRequest(request: ListSelectionRequest): void {
        if (!this.zoneId || request.mapId !== `geoapp-map-zone-${this.zoneId}`) {
            return;
        }

        const next = new Set(this.selectedGeocacheIds);
        switch (request.mode) {
            case 'clear':
                next.clear();
                break;
            case 'add':
                for (const id of request.geocacheIds) { next.add(id); }
                break;
            case 'remove':
                for (const id of request.geocacheIds) { next.delete(id); }
                break;
            default:
                for (const id of request.geocacheIds) {
                    if (next.has(id)) { next.delete(id); } else { next.add(id); }
                }
        }

        // Nouvelle référence de tableau : le tableau en dépend pour se réaligner.
        this.selectedGeocacheIds = [...next];
        this.notifyZoneStatusChanged();
        this.update();
    }

    /** Carte associée à la zone courante, si elle est ouverte. */
    private findZoneMapWidget(): MapWidget | undefined {
        if (!this.zoneId) { return undefined; }
        const widgetId = `geoapp-map-zone-${this.zoneId}`;
        return this.mapWidgetFactory.findMap(widgetId);
    }

    private async reloadZonesList(): Promise<void> {
        const zoneId = this.zoneId;
        try {
            const all = await this.zonesService.list<ZoneDto>(false, true);
            if (this.zoneId !== zoneId) {
                return;
            }
            // Les cibles de copie, de déplacement et d'import sont de vraies zones.
            this.zones = all.filter(zone => !zone.is_folder);
            const folder = all.find(zone => zone.is_folder && zone.id === zoneId);
            if (folder) {
                const memberIds = new Set(folder.zone_ids ?? []);
                this.folderZones = this.zones.filter(zone => memberIds.has(zone.id));
                if (!this.folderZones.some(zone => zone.id === this.importZoneId)) {
                    this.importZoneId = this.folderZones[0]?.id;
                }
            } else {
                this.folderZones = undefined;
                this.importZoneId = undefined;
            }
            this.update();
        } catch (e) {
            console.error('[ZoneGeocachesWidget] Failed to reload zones list', e);
        }
    }

    /**
     * Zone où écrire (ajout par code, imports) : la zone affichée, ou la zone
     * choisie dans l'en-tête quand le tableau montre un dossier.
     */
    private async resolveWriteZoneId(): Promise<number | undefined> {
        if (!this.zoneId) {
            this.messages.warn('Zone active manquante');
            return undefined;
        }
        await this.zonesLoaded;
        if (!this.folderZones) {
            return this.zoneId;
        }
        if (this.importZoneId === undefined) {
            this.messages.warn('Ce dossier ne contient aucune zone : rangez-y une zone avant d\'importer.');
            return undefined;
        }
        return this.importZoneId;
    }

    protected readonly handleImportZoneChange = (zoneId: number): void => {
        this.importZoneId = zoneId;
        this.update();
    };

    /**
     * Rafraîchissement incrémental : recharge uniquement les lignes du tableau
     * (pas la liste des zones, pas de réouverture/activation de la carte). La
     * carte associée est tout de même mise à jour via onFilteredDataChange
     * déclenché par le re-rendu du tableau. Ne touche pas à l'état `loading`
     * pour éviter de masquer le tableau pendant un refresh externe.
     */
    private async reloadRows(): Promise<void> {
        if (!this.zoneId) {
            return;
        }
        const zoneId = this.zoneId;
        try {
            const rows = await this.zonesService.listGeocaches<Geocache>(zoneId);
            if (this.zoneId !== zoneId) {
                return;
            }
            this.rows = rows;
            this.loadedZoneId = zoneId;
            this.notifyZoneStatusChanged();
            this.update();
        } catch (e) {
            console.error('[ZoneGeocachesWidget] reloadRows error', e);
        }
    }

    /**
     * Debounce de `reloadRows` pour les événements `onDidChangeGeocache` : un envoi
     * de logs en lot émet un événement par géocache, on ne recharge qu'une fois
     * la rafale terminée.
     */
    private scheduleReloadRows(): void {
        if (typeof window === 'undefined') {
            return;
        }
        if (this.reloadRowsDebounceTimer !== undefined) {
            window.clearTimeout(this.reloadRowsDebounceTimer);
        }
        this.reloadRowsDebounceTimer = window.setTimeout(() => {
            this.reloadRowsDebounceTimer = undefined;
            void this.reloadRows();
        }, 300);
    }

    /**
     * Charge « qui a trouvé quoi » depuis la base locale (aucun appel à
     * geocaching.com : la collecte se fait via analyzeFriendFinds).
     */
    /**
     * Signaux d'analyse IA pour les caches affichées.
     *
     * Appelé après le chargement des lignes, parce qu'il a besoin de leurs codes GC. Le
     * service met en cache, y compris les absences : redessiner la table ne relance pas
     * de requête. Un plan enregistré vide ce cache, ce qui rafraîchit les badges.
     */
    protected async loadOutingFlags(): Promise<void> {
        const codes = this.rows.map(row => row.gc_code).filter(Boolean);
        if (codes.length === 0) {
            this.outingFlags = {};
            return;
        }
        try {
            const flags = await this.outingPlanService.fetchFlags(codes);
            // Nouvelle référence d'objet : la colonne « Sortie » en dépend.
            this.outingFlags = Object.fromEntries(flags);
            this.update();
        } catch (error) {
            // Les badges sont un confort : leur absence ne doit pas gêner la zone.
            console.debug('[ZoneGeocaches] drapeaux de sortie indisponibles:', error);
        }
    }

    /**
     * Charge « qui a trouvé quoi » sur la zone, pour la colonne « 👥 » et le code
     * couleur des lignes.
     */
    protected async loadFriendFinds(): Promise<void> {
        if (!this.zoneId) {
            return;
        }
        try {
            const finds = await this.friendsService.loadZoneFinds(this.zoneId);
            // Nouvelle référence d'objet : la colonne « Amis » du tableau en dépend.
            this.friendFinds = { ...finds };
            this.update();
        } catch (error) {
            // Fonctionnalité optionnelle : son absence ne doit pas gêner la zone.
            console.debug('[ZoneGeocaches] friend finds indisponibles:', error);
        }
    }

    /**
     * Charge l'état des scans par ami depuis la base locale.
     *
     * Permet d'afficher « 5/16 vérifiés » dans le bouton et de skip les amis
     * dont le scan est frais lors d'un re-scan incrémental.
     */
    protected async loadFriendScans(): Promise<void> {
        if (!this.zoneId) {
            return;
        }
        try {
            this.friendScans = await this.friendsService.loadZoneScans(this.zoneId);
            this.update();
        } catch (error) {
            console.debug('[ZoneGeocaches] friend scans indisponibles:', error);
        }
    }

    /**
     * Détermine, ami par ami, quelles caches de la zone il a trouvées.
     *
     * Analyse en **streaming NDJSON** : un seul ``fetch`` vers
     * ``/finds/sync-zone-stream`` consomme la réponse ligne par ligne pour
     * afficher une progression réelle. La boucle est côté serveur, ce qui
     * permet au backend de respecter le ``Retry-After`` du 429 (backoff) au
     * lieu d'abandonner au premier throttling.
     *
     * Scan incrémental : les amis dont le scan est frais (récent + boîte
     * inchangée) sont skip côté serveur, sauf si ``forceAll`` est vrai.
     * L'utilisateur peut interrompre l'analyse via le bouton « Annuler »
     * (``AbortController``).
     */
    protected analyzeFriendFinds = async (
        forceAll: boolean = false,
        friends?: string[],
        gcCodes?: string[],
    ): Promise<void> => {
        if (!this.zoneId || this.friendFindsProgress) {
            return;
        }

        // Estimation préalable (1 requête) : une zone dispersée produit une boîte
        // englobante démesurée, et l'analyse peut alors durer des dizaines de minutes.
        // Skip l'estimation si on analyse un sous-ensemble de caches (c'est ciblé).
        if (!gcCodes || gcCodes.length === 0) {
            try {
                const estimate = await this.friendsService.estimateZoneScan(this.zoneId);

                if (estimate?.success && estimate.searched_caches > 10 * Math.max(estimate.zone_caches, 1)) {
                    // Durée calculée côté serveur : vrai nombre d'amis et
                    // stratégie réelle — un « × 16 » en dur multipliait le coût
                    // par ami même quand le scan choisit le logbook, dont le
                    // coût est par cache.
                    const minutes = Math.ceil(estimate.estimated_seconds / 60);
                    const confirmed = await new ConfirmDialog({
                        title: 'Analyse longue',
                        msg: `Les caches de cette zone sont dispersées : il faut balayer ${estimate.searched_caches} `
                            + `caches pour ${estimate.zone_caches} dans la zone, soit environ ${minutes} min `
                            + 'pour tous vos amis (geocaching.com limite fortement les recherches). Continuer ?',
                        ok: 'Lancer', cancel: 'Annuler'
                    }).open();
                    if (!confirmed) {
                        return;
                    }
                }
            } catch (error) {
                console.debug('[ZoneGeocaches] estimation indisponible:', error);
            }
        }

        this.analyzeAbortController = new AbortController();
        this.friendFindsProgress = { done: 0, total: 0 };
        this.update();

        let scanned = 0;
        let skipped = 0;
        let withFriends = 0;
        let rateLimited = false;
        let cachesScanned = 0;
        let cacheErrors = 0;

        try {
            const response = await this.friendsService.startZoneScanStream(
                this.zoneId,
                {
                    force_all: forceAll,
                    ...(friends && friends.length > 0 ? { friends } : {}),
                    ...(gcCodes && gcCodes.length > 0 ? { gc_codes: gcCodes } : {}),
                },
                this.analyzeAbortController.signal,
            );

            if (!response.body) {
                this.messages.error('Réponse streaming non supportée par le backend.');
                return;
            }

            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let buffer = '';

            const handleLine = (line: string): void => {
                const trimmed = line.trim();
                if (!trimmed) {
                    return;
                }
                try {
                    const data = JSON.parse(trimmed) as FriendScanStreamEvent;
                    switch (data.phase) {
                        case 'start':
                            this.friendFindsProgress = {
                                done: 0,
                                total: data.to_scan ?? 0,
                            };
                            skipped = data.skipped ?? 0;
                            break;
                        case 'progress':
                            scanned = data.done ?? scanned;
                            this.friendFindsProgress = {
                                done: data.done,
                                total: data.total,
                                friend: data.friend,
                            };
                            break;
                        case 'cache':
                            // Scan logbook : progression par cache traitée, pas
                            // par ami — 'scanned' (résumé en amis) n'est pas
                            // mis à jour ici.
                            this.friendFindsProgress = {
                                done: data.done,
                                total: data.total,
                                cache: data.gc_code,
                            };
                            break;
                        case 'rate_limited':
                            rateLimited = true;
                            this.messages.warn(data.message || 'Geocaching.com limite les recherches.');
                            break;
                        case 'error':
                            if (data.friend) {
                                this.messages.error(`${data.friend}: ${data.message}`);
                            } else {
                                this.messages.error(data.message || 'Erreur during scan.');
                            }
                            break;
                        case 'done':
                            scanned = data.scanned ?? scanned;
                            withFriends = data.with_friends ?? 0;
                            rateLimited = data.rate_limited ?? rateLimited;
                            cachesScanned = data.caches_scanned ?? 0;
                            cacheErrors = data.cache_errors ?? 0;
                            break;
                    }
                    this.update();
                } catch (e) {
                    console.error('[ZoneGeocaches] Unparsable stream line:', e);
                }
            };

            for (;;) {
                const { done, value } = await reader.read();
                if (done) {
                    break;
                }
                buffer += decoder.decode(value, { stream: true });
                const lines = buffer.split('\n');
                buffer = lines.pop() || '';
                lines.forEach(handleLine);
            }
            handleLine(buffer);

        } catch (error) {
            const cancelled = error instanceof DOMException && error.name === 'AbortError';
            if (cancelled) {
                this.messages.info(`Analyse interrompue après ${scanned} ami(s).`);
            } else {
                this.messages.error("Erreur pendant l'analyse : " + error);
            }
            this.setAnalysisSummary({
                scanned,
                skipped,
                withFriends,
                rateLimited,
                cancelled,
                cachesScanned,
                cacheErrors,
                at: new Date().toISOString(),
            });
            // Sans ce retour, l'exécution enchaînait sur le compte rendu de
            // succès ci-dessous : le résumé « interrompue »/« erreur » était
            // aussitôt écrasé (cancelled repassait à false) et un toast de
            // succès s'affichait par-dessus. Le `finally` s'exécute avant le
            // retour : le nettoyage est assuré.
            return;
        } finally {
            this.friendFindsProgress = null;
            this.analyzeAbortController = undefined;
            await this.loadFriendFinds();
            await this.loadFriendScans();
            this.update();
        }

        // Résumé persistant (pas juste un toast) : reste affiché jusqu'à la
        // prochaine analyse, pour que l'utilisateur puisse le relire.
        this.setAnalysisSummary({
            scanned,
            skipped,
            withFriends,
            rateLimited,
            cancelled: false,
            cachesScanned,
            cacheErrors,
            at: new Date().toISOString(),
        });
        if (scanned > 0 && !rateLimited) {
            const skipMsg = skipped > 0 ? ` (${skipped} skip, scan récent)` : '';
            // Scan logbook : le travail s'est fait par cache, pas par ami.
            const cacheMsg = cachesScanned > 0
                ? `${cachesScanned} cache(s) parcourue(s), ${cacheErrors > 0 ? `${cacheErrors} en échec, ` : ''}${scanned} ami(s) couvert(s)`
                : `${scanned} ami(s) analysé(s)${skipMsg}`;
            this.messages.info(
                `${cacheMsg} : ${withFriends} cache(s) de la zone trouvée(s) par au moins un ami.`
            );
        }
    };

    /**
     * Enregistre le compte rendu d'une analyse.
     *
     * Une analyse interrompue par la fin de la sortie termine son `catch` après
     * `exitOutingMode()` : sans cette garde, elle réécrirait un résumé qui
     * réapparaîtrait à la prochaine sortie sur la zone.
     */
    protected setAnalysisSummary(summary: FriendAnalysisSummary): void {
        this.lastAnalysisSummary = this.outingMode ? summary : null;
    }

    /** Interrompt l'analyse streaming en cours (bouton « Annuler »). */
    protected cancelAnalyzeFriendFinds = (): void => {
        this.analyzeAbortController?.abort();
    };

    /**
     * Applique une sortie en mémoire (sans persistance) et remet à jour tout ce
     * qui en dépend. Point de passage unique : l'état de la sortie et le Set
     * d'amis actifs ne peuvent pas diverger.
     */
    protected applyOuting(next: FriendOuting | null): void {
        this.outing = next;
        this.activeFriendsSet = new Set(next?.friends ?? []);
    }

    /** Applique une sortie et l'écrit dans le stockage (ensemble par zone). */
    protected commitOuting(next: FriendOuting): void {
        const base: ZoneOutings = this.zoneOutings
            ?? { zoneId: next.zoneId, outings: [], activeName: null };
        const nextSet = upsertZoneOuting(base, next);
        if (!nextSet) {
            return; // limite de sorties atteinte : le panneau garde le contrôle
        }
        this.zoneOutings = nextSet;
        this.applyOuting(next);
        void saveZoneOutings(this.storageService, nextSet);
        this.update();
    }

    /** Persiste l'ensemble courant sans changer la sortie active. */
    protected persistZoneOutings(): void {
        if (this.zoneOutings) {
            void saveZoneOutings(this.storageService, this.zoneOutings);
        }
    }

    /**
     * Restaure les sorties enregistrées pour une zone, si elles existent.
     *
     * Préparer une sortie coûte plusieurs analyses réseau, chacune limitée par
     * geocaching.com : fermer l'onglet ne doit pas les jeter. Seule la sortie
     * active réactive le mode — un utilisateur qui a quitté le mode ne doit pas
     * le voir ressusciter à la réouverture. Le bandeau signale la restauration,
     * parce qu'un mode réactivé tout seul serait sinon une table qui filtre et
     * colore sans raison apparente.
     */
    protected async restoreOuting(zoneId: number): Promise<void> {
        const stored = await loadZoneOutings(this.storageService, zoneId);
        // La zone a pu changer pendant la lecture : ne rien restaurer par-dessus.
        if (!stored || this.zoneId !== zoneId) {
            return;
        }
        this.zoneOutings = stored;
        const active = stored.activeName ? findZoneOuting(stored, stored.activeName) : undefined;
        if (!active) {
            return;
        }
        this.applyOuting(active);
        this.friendFilter = 'none';
        this.outingRestored = true;
        this.update();
        void this.loadAccountFriends();
        void this.loadFriendGroups();
    }

    /**
     * Relit les sorties depuis le stockage après une écriture externe (tools IA).
     * Contrairement à `restoreOuting`, la sortie courante est toujours remplacée
     * par l'état lu — le désactiver côté agent doit quitter le mode.
     */
    protected async reloadOutingsFromStorage(zoneId: number): Promise<void> {
        const stored = await loadZoneOutings(this.storageService, zoneId);
        if (this.zoneId !== zoneId) {
            return;
        }
        this.zoneOutings = stored;
        const active = stored?.activeName ? findZoneOuting(stored, stored.activeName) : undefined;
        this.applyOuting(active ?? null);
        if (!active) {
            this.friendFilter = 'none';
            this.outingRestored = false;
        }
        this.update();
    }

    /**
     * Entre en mode sortie. Le périmètre est la sélection courante si elle existe,
     * sinon toute la zone (`gcCodes` vide). Une nouvelle sortie nommée est créée ;
     * les sorties déjà enregistrées restent sélectionnables dans le panneau.
     */
    protected enterOutingMode = (ids: number[] = []): void => {
        if (!this.zoneId) { return; }
        this.outingRestored = false;
        const name = nextOutingName(this.zoneOutings?.outings ?? []);
        this.commitOuting(createFriendOuting(this.zoneId, name, this.outing?.friends ?? [], this.gcCodesOf(ids)));
        void this.loadAccountFriends();
        void this.loadFriendGroups();
    };

    /** Bascule le mode sur une autre sortie enregistrée de la zone. */
    protected switchOuting = (name: string): void => {
        if (!this.zoneOutings) { return; }
        const found = findZoneOuting(this.zoneOutings, name);
        if (found && found.name !== this.outing?.name) {
            this.zoneOutings = { ...this.zoneOutings, activeName: found.name };
            this.applyOuting(found);
            this.friendFilter = 'none';
            this.persistZoneOutings();
            this.update();
        }
    };

    /**
     * Enregistre la sortie courante sous un nom — nouveau ou existant (il est
     * alors remplacé). « Enregistrer sous » couvre aussi le renommage.
     */
    protected saveOutingAs = (name: string): void => {
        if (!this.outing || !this.zoneId || !name.trim()) { return; }
        this.commitOuting(createFriendOuting(this.zoneId, name, this.outing.friends, this.outing.gcCodes));
    };

    /**
     * Supprime une sortie enregistrée. Si c'était l'active, le mode sortie est
     * quitté ; les autres sorties de la zone survivent.
     */
    protected deleteOuting = (name: string): void => {
        if (!this.zoneOutings || !this.zoneId) { return; }
        const wasActive = this.outing?.name.toLowerCase() === name.trim().toLowerCase();
        const next = removeZoneOuting(this.zoneOutings, name);
        this.zoneOutings = next.outings.length > 0 ? next : null;
        if (wasActive) {
            this.leaveOutingModeState();
        }
        if (this.zoneOutings) {
            this.persistZoneOutings();
        } else {
            void clearZoneOutings(this.storageService, this.zoneId);
        }
        this.update();
    };

    /** Change les amis emmenés. */
    protected updateOutingFriends = (friends: string[]): void => {
        if (!this.outing) { return; }
        this.commitOuting(updateFriendOuting(this.outing, { friends }));
    };

    /** Charge les groupes d'amis persistés (confort de préparation, pas critique). */
    protected async loadFriendGroups(): Promise<void> {
        this.friendGroups = await loadFriendGroups(this.storageService);
        this.update();
    }

    /** Emmène les membres d'un groupe enregistré. */
    protected applyFriendGroup = (name: string): void => {
        const group = findFriendGroup(this.friendGroups, name);
        if (group) {
            this.updateOutingFriends(group.friends);
        }
    };

    /** Enregistre les amis cochés de la sortie courante sous un nom de groupe. */
    protected saveFriendGroup = (name: string): void => {
        if (!this.outing) { return; }
        const next = upsertFriendGroup(this.friendGroups, name, this.outing.friends);
        if (!next) {
            return; // nom vide ou limite atteinte : le panneau garde le contrôle
        }
        this.friendGroups = next;
        void saveFriendGroups(this.storageService, next);
        this.update();
    };

    /** Supprime un groupe enregistré. */
    protected deleteFriendGroup = (name: string): void => {
        this.friendGroups = removeFriendGroup(this.friendGroups, name);
        void saveFriendGroups(this.storageService, this.friendGroups);
        this.update();
    };

    /** Change le périmètre de caches analysées (IDs de géocaches de la zone). */
    protected updateOutingCaches = (ids: number[]): void => {
        if (!this.outing) { return; }
        this.commitOuting(updateFriendOuting(this.outing, { gcCodes: this.gcCodesOf(ids) }));
    };

    /**
     * Remet à zéro tout ce qui n'a de sens que dans le mode sortie — le filtre,
     * dont le contrôle disparaît avec le panneau amis et qui masquerait sinon des
     * caches de façon invisible, ainsi que le résumé et la progression de
     * l'analyse. Une analyse en cours appartient à la sortie : l'abandonner,
     * sinon son flux continuerait d'écrire dans un état que plus personne
     * n'affiche.
     */
    protected leaveOutingModeState(): void {
        this.applyOuting(null);
        this.friendFilter = 'none';
        this.outingRestored = false;
        this.lastAnalysisSummary = null;
        this.analyzeAbortController?.abort();
        this.friendFindsProgress = null;
    }

    /**
     * Quitte le mode sortie : la sortie nommée reste enregistrée (on y revient
     * par le sélecteur du panneau ou à la prochaine entrée en mode), seule la
     * marque « active » est levée — rouvrir la zone ne réactive rien.
     */
    protected exitOutingMode = (): void => {
        this.leaveOutingModeState();
        if (this.zoneOutings) {
            this.zoneOutings = deactivateZoneOutings(this.zoneOutings);
            this.persistZoneOutings();
        }
        this.update();
    };

    /** Ferme le bandeau de restauration. */
    protected dismissOutingRestored = (): void => {
        this.outingRestored = false;
        this.update();
    };

    /** Change le filtre de table du mode sortie. */
    protected setFriendFilter = (filter: FriendFilter): void => {
        this.friendFilter = filter;
        this.update();
    };

    /** IDs de géocaches -> codes GC, dans l'ordre des lignes de la zone. */
    protected gcCodesOf(ids: number[]): string[] {
        if (!ids || ids.length === 0) { return []; }
        const wanted = new Set(ids);
        return this.rows.filter(row => wanted.has(row.id)).map(row => row.gc_code).filter(Boolean);
    }

    /** Bascule l'activation d'un ami dans la barre d'amis actifs. */
    protected toggleActiveFriend = (friend: string): void => {
        if (!this.outing) { return; }
        const friends = this.activeFriends.has(friend)
            ? this.outing.friends.filter(name => name !== friend)
            : [...this.outing.friends, friend];
        this.updateOutingFriends(friends);
    };

    /** Remplace les amis de la sortie (boutons « Tout » / « Rien » du panneau). */
    protected setActiveFriends = (friends: string[]): void => {
        this.updateOutingFriends(friends);
    };

    /** Sonde le backend puis recharge l'analyse si la connexion est revenue. */
    protected retryBackendConnection = async (): Promise<void> => {
        if (await this.apiClient.probeBackend()) {
            void this.loadFriendFinds();
        }
        this.update();
    };

    /**
     * Export CSV de la matrice « qui a trouvé quoi », limitée au périmètre de
     * la sortie. La sémantique oui/non/? est celle de `friend-scan-state` :
     * un « non » n'apparaît que sur couverture fiable.
     */
    protected exportOutingCsv = (): void => {
        if (!this.outing) { return; }
        const scope = outingScopeGcCodes(this.outing, this.rows.map(r => r.gc_code).filter(Boolean));
        const rows = scope
            ? this.rows.filter(r => scope.includes(r.gc_code))
            : this.rows;
        const csv = outingMatrixCsv(rows, this.outing.friends, this.friendFinds, this.friendScans);
        const slug = (this.zoneName ?? 'zone').toLowerCase()
            .replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-+|-+$/g, '');
        const filename = `sortie-${slug || 'zone'}-${new Date().toISOString().slice(0, 10)}.csv`;
        const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement('a');
        anchor.href = url;
        anchor.download = filename;
        anchor.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        this.messages.info(`Export CSV : ${this.outing.friends.length} ami(s) × ${rows.length} cache(s).`);
    };

    /**
     * Charge la liste d'amis du compte pour le panneau de sortie.
     *
     * Sans elle, on ne peut cocher que les amis déjà croisés dans une analyse de
     * cette zone — impossible d'en ajouter un nouveau. Le chargement est silencieux
     * côté toast : le panneau affiche l'échec lui-même, avec un « Réessayer », et
     * garde les amis connus localement en attendant.
     */
    protected async loadAccountFriends(force: boolean = false): Promise<void> {
        if (this.friendsListLoading || (!force && this.accountFriends.length > 0)) {
            return;
        }
        this.friendsListLoading = true;
        this.friendsListError = null;
        this.update();
        try {
            const response = await this.friendsService.getFriends(force);
            if (response.success) {
                this.accountFriends = response.friends ?? [];
            } else {
                this.friendsListError = response.error_message ?? 'Liste d\'amis indisponible.';
            }
        } catch (error) {
            this.friendsListError = getErrorMessage(error, 'Liste d\'amis indisponible.');
        } finally {
            this.friendsListLoading = false;
            this.update();
        }
    }

    /** Recharge la liste d'amis en ignorant le cache (bouton « Réessayer »). */
    protected reloadAccountFriends = (): void => {
        void this.loadAccountFriends(true);
    };

    /** Le périmètre devient la sélection courante du tableau. */
    protected replaceOutingCachesWithSelection = (): void => {
        this.updateOutingCaches(this.selectedGeocacheIds);
    };

    /**
     * La sélection s'ajoute au périmètre (bouton du panneau, ou « 👥 Ajouter à la
     * sortie » de la barre d'actions du tableau, qui passe ses propres IDs).
     */
    protected addSelectionToOutingCaches = (ids: number[] = this.selectedGeocacheIds): void => {
        if (!this.outing || ids.length === 0) { return; }
        // Un périmètre vide vaut « toute la zone » : il n'y a rien à y ajouter, et
        // le dire vaut mieux qu'un bouton qui ne fait rien.
        if (this.outing.gcCodes.length === 0) {
            this.messages.info('La sortie couvre déjà toute la zone.');
            return;
        }
        this.commitOuting(updateFriendOuting(this.outing, {
            gcCodes: [...this.outing.gcCodes, ...this.gcCodesOf(ids)],
        }));
    };

    /**
     * La sélection courante sort du périmètre.
     *
     * Retirer des caches d'une sortie « toute la zone » oblige à matérialiser les
     * codes GC restants : le périmètre devient un vrai sous-ensemble, ce qui coûte
     * le skip incrémental du backend mais reste ce que l'utilisateur a demandé.
     */
    protected removeSelectionFromOutingCaches = (): void => {
        if (!this.outing || this.selectedGeocacheIds.length === 0) { return; }
        const removed = new Set(this.gcCodesOf(this.selectedGeocacheIds));
        const current = this.outing.gcCodes.length > 0
            ? this.outing.gcCodes
            : this.rows.map(row => row.gc_code).filter(Boolean);
        const kept = current.filter(code => !removed.has(code));
        if (kept.length === 0) {
            this.messages.warn('Le périmètre de la sortie ne peut pas être vide.');
            return;
        }
        this.commitOuting(updateFriendOuting(this.outing, { gcCodes: kept }));
    };

    /** Le périmètre redevient « toute la zone ». */
    protected resetOutingCachesToZone = (): void => {
        if (!this.outing) { return; }
        this.commitOuting(updateFriendOuting(this.outing, { gcCodes: [] }));
    };

    /** Lance l'analyse sur les amis de la sortie × son périmètre. */
    protected analyzeActiveFriends = async (): Promise<void> => {
        const friends = Array.from(this.activeFriends);
        if (friends.length === 0) { return; }
        const scope = outingScopeGcCodes(this.outing, this.rows.map(row => row.gc_code).filter(Boolean));
        await this.analyzeFriendFinds(false, friends, scope);
    };

    protected async load(): Promise<void> {
        if (!this.zoneId) { return; }
        const zoneId = this.zoneId;
        this.loading = true;
        this.update();
        try {
            // Charger les géocaches
            const rows = await this.zonesService.listGeocaches<Geocache>(zoneId);
            // Une bascule de zone entre-temps rend ces lignes obsolètes.
            if (this.zoneId !== zoneId) {
                return;
            }
            this.rows = rows;
            this.loadedZoneId = zoneId;
            this.notifyZoneStatusChanged();

            // « Qui a trouvé quoi » : lecture locale, sans réseau geocaching.com.
            void this.loadFriendFinds();
            // Signaux de la dernière analyse de sortie : lecture locale également.
            void this.loadOutingFlags();
            // État des scans (vérifié le…, obsolète…) : lecture locale.
            void this.loadFriendScans();

            // NB : la liste des zones (cibles copy/move) n'est PAS rechargée ici.
            // Elle est chargée une fois dans setZone() puis tenue à jour via
            // l'événement onDidChangeZoneList — inutile de la refetch à chaque action.

            // Charger les géocaches sur la carte (avec waypoints)
            const geocachesWithCoords = this.rows.filter(gc =>
                gc.latitude !== null &&
                gc.latitude !== undefined &&
                gc.longitude !== null &&
                gc.longitude !== undefined
            );

            // L'ouverture automatique dépend du réglage local « Ouverture des
            // cartes » : en mode manuel, une carte déjà ouverte est seulement
            // rafraîchie (jamais recréée ni mise au premier plan).
            if (this.zoneId && this.zoneName) {
                const mapGeocaches = geocachesWithCoords.map(gc => this.toMapGeocache(gc));
                if (shouldOpenContextMap(this.mapOpening, 'zone')) {
                    this.mapWidgetFactory.openMapForZone(this.zoneId, this.zoneName, mapGeocaches);
                } else {
                    const existing = this.mapWidgetFactory.findMap(`geoapp-map-zone-${this.zoneId}`);
                    existing?.loadGeocaches(mapGeocaches);
                }
            }

        } catch (e) {
            console.error('ZoneGeocachesWidget: load error', e);
            this.messages.warn('Impossible de charger les géocaches de la zone');
        } finally {
            this.loading = false;
            this.update();
        }
    }

    /**
     * Fenêtre d'undo après une suppression : le toast reste affiché ce délai,
     * « Annuler » y met fin sans que rien n'ait été supprimé.
     */
    protected static readonly DELETE_UNDO_MS = 10_000;

    /**
     * Programme la suppression de `ids` : les lignes passent en attente
     * (estompées) et le DELETE part à l'échéance, sauf si « Annuler » est
     * cliqué dans le toast. Plus de boîte de confirmation — l'undo la remplace.
     *
     * Un second lot pendant qu'un autre attend force le premier à partir tout
     * de suite : pas de file d'attente invisible ni de toast concurrent.
     */
    protected scheduleDelete(ids: number[]): void {
        void this.commitPendingDeletes();
        const batch = ++this.pendingDeleteBatch;
        for (const id of ids) {
            this.pendingDeleteIds.add(id);
        }
        this.update();
        this.pendingDeleteTimer = window.setTimeout(
            () => { void this.commitPendingDeletes(); },
            ZoneGeocachesWidget.DELETE_UNDO_MS
        );
        void this.announcePendingDelete(ids, batch);
    }

    /**
     * Toast d'undo. Une notification de progression plutôt qu'un `info` : Theia
     * ne ferme jamais tout seul un message qui porte une action, « Annuler »
     * serait resté cliquable après l'échéance, sans plus rien annuler. Celle-ci
     * se ferme par programme (`closePendingDeleteToast`) dès que le lot part, et
     * sa barre montre le temps qu'il reste pour changer d'avis.
     */
    private async announcePendingDelete(ids: number[], batch: number): Promise<void> {
        const progress = await this.messages.showProgress({
            text: ids.length === 1
                ? 'Géocache supprimée — Annuler pour la conserver'
                : `${ids.length} géocache${ids.length > 1 ? 's' : ''} supprimée${ids.length > 1 ? 's' : ''} — Annuler pour les conserver`,
            actions: ['Annuler'],
            options: { cancelable: false, location: 'notification' }
        });
        // Le lot a pu partir pendant l'ouverture du toast (second « Supprimer »,
        // changement de zone) : il n'y a déjà plus rien à annuler.
        if (batch !== this.pendingDeleteBatch) {
            progress.cancel();
            return;
        }
        this.pendingDeleteProgress = progress;
        const startedAt = Date.now();
        const total = ZoneGeocachesWidget.DELETE_UNDO_MS;
        this.pendingDeleteCountdown = window.setInterval(() => {
            progress.report({ work: { done: Math.min(total, Date.now() - startedAt), total } });
        }, 250);

        // Une fermeture par programme résout avec « Cancel », jamais « Annuler » :
        // seul un vrai clic sur le bouton passe ce test.
        const action = await progress.result;
        if (action !== 'Annuler' || batch !== this.pendingDeleteBatch) {
            return;
        }
        this.closePendingDeleteToast();
        if (this.pendingDeleteTimer !== undefined) {
            window.clearTimeout(this.pendingDeleteTimer);
            this.pendingDeleteTimer = undefined;
        }
        for (const id of ids) {
            this.pendingDeleteIds.delete(id);
        }
        this.update();
    }

    /** Ferme le toast d'undo et arrête son décompte (sans effet s'il n'y en a pas). */
    private closePendingDeleteToast(): void {
        if (this.pendingDeleteCountdown !== undefined) {
            window.clearInterval(this.pendingDeleteCountdown);
            this.pendingDeleteCountdown = undefined;
        }
        this.pendingDeleteProgress?.cancel();
        this.pendingDeleteProgress = undefined;
    }

    /**
     * Exécute les suppressions en attente. Appelé par le timer, par un nouveau
     * lot (`scheduleDelete`), ou au changement de zone / fermeture : une
     * suppression confirmée ne doit pas se perdre silencieusement.
     */
    protected async commitPendingDeletes(): Promise<void> {
        if (this.pendingDeleteTimer !== undefined) {
            window.clearTimeout(this.pendingDeleteTimer);
            this.pendingDeleteTimer = undefined;
        }
        const ids = [...this.pendingDeleteIds];
        this.pendingDeleteIds.clear();
        // Invalide le lot : un « Annuler » cliqué après l'échéance ne doit pas
        // faire croire à un undo sur des caches déjà supprimées.
        this.pendingDeleteBatch++;
        this.closePendingDeleteToast();
        if (ids.length === 0) {
            return;
        }
        let errorCount = 0;
        await this.runBulkWithProgress(ids, async id => {
            try {
                await this.geocachesService.delete(id);
            } catch (e) {
                console.error('Delete error', e);
                errorCount++;
            }
        }, { title: `Suppression · ${ids.length} cache${ids.length > 1 ? 's' : ''}`, errorCount: () => errorCount });
        this.update();
        await this.refreshZoneData();
        if (errorCount > 0) {
            this.messages.warn(`${ids.length - errorCount} géocache${ids.length - errorCount > 1 ? 's' : ''} supprimée${ids.length - errorCount > 1 ? 's' : ''}, ${errorCount} en erreur`);
        }
    }

    protected handleDeleteSelected(ids: number[]): void {
        this.scheduleDelete(ids);
    }

    protected async handleRefreshSelected(ids: number[]): Promise<void> {
        let refreshedCount = 0;
        let errorCount = 0;
        // Concurrence volontairement basse : chaque refresh scrape geocaching.com,
        // trop de requêtes en parallèle risquerait un rate-limit côté source.
        await this.runBulkWithProgress(ids, async id => {
            try {
                await this.geocachesService.refresh(id);
                refreshedCount++;
            } catch (e) {
                console.error('Refresh error', e);
                errorCount++;
            }
        }, { title: `Actualisation · ${ids.length} cache${ids.length > 1 ? 's' : ''}`, concurrency: 3, errorCount: () => errorCount });

        await this.load();

        if (errorCount > 0) {
            this.messages.warn(`${refreshedCount} géocache${refreshedCount > 1 ? 's' : ''} rafraîchie${refreshedCount > 1 ? 's' : ''}, ${errorCount} en erreur`);
        }
    }

    protected handleDelete(id: number, _gcCode: string): void {
        this.scheduleDelete([id]);
    }

    protected async handleRefresh(id: number): Promise<void> {
        const gcCode = this.rows.find(r => r.id === id)?.gc_code;
        const activity = activities.start(`Actualisation d’une géocache${gcCode ? ` · ${gcCode}` : ''}`, this.zoneName);
        try {
            await this.geocachesService.refresh(id);
            activity.finish('success', 'Géocache rafraîchie');
            await this.load();
        } catch (e) {
            console.error('Refresh error', e);
            activity.finish('error', 'Erreur lors du rafraîchissement');
            this.messages.error('Erreur lors du rafraîchissement');
        }
    }

    protected async handleMove(geocache: Geocache, targetZoneId: number): Promise<void> {
        try {
            await this.geocachesService.move(geocache.id, targetZoneId);
            this.messages.info(`Géocache ${geocache.gc_code} déplacée`);
            await this.refreshZoneData();
        } catch (e) {
            console.error('Move error', e);
            this.messages.error(getErrorMessage(e, 'Erreur lors du déplacement'));
        }
    }

    protected async handleCopy(geocache: Geocache, targetZoneId: number): Promise<void> {
        try {
            await this.geocachesService.copy(geocache.id, targetZoneId);
            this.messages.info(`Géocache ${geocache.gc_code} copiée vers la zone cible`);
            await this.refreshZoneData();
        } catch (e) {
            console.error('Copy error', e);
            this.messages.error(getErrorMessage(e, 'Erreur lors de la copie'));
        }
    }

    protected async handleCopySelected(geocacheIds: number[]): Promise<void> {
        this.copySelectedDialog = { geocacheIds };
        this.update();
    }

    protected closeCopySelectedDialog(): void {
        this.copySelectedDialog = null;
        this.update();
    }

    protected async performCopySelected(geocacheIds: number[], targetZoneId: number): Promise<void> {
        let copiedCount = 0;
        let alreadyExistsCount = 0;
        let errorCount = 0;
        const targetZoneName = this.zones.find(z => z.id === targetZoneId)?.name || `Zone ${targetZoneId}`;

        // Fermer immédiatement le dialog : la barre de progression prend le relais
        this.closeCopySelectedDialog();

        await this.runBulkWithProgress(geocacheIds, async geocacheId => {
            // Ignorer les ids absents des données actuelles
            const geocache = this.rows.find(g => g.id === geocacheId);
            if (!geocache) {
                return;
            }
            try {
                await this.geocachesService.copy(geocacheId, targetZoneId);
                copiedCount++;
            } catch (e) {
                if (this.isAlreadyExistsError(e)) {
                    alreadyExistsCount++;
                    return;
                }
                console.error(`Copy error for geocache ${geocacheId}:`, e);
                errorCount++;
            }
        }, { title: `Copie · ${geocacheIds.length} cache${geocacheIds.length > 1 ? 's' : ''}`, errorCount: () => errorCount });

        await this.refreshZoneData();

        // Afficher le résultat
        let message = '';
        if (copiedCount > 0) {
            message += `${copiedCount} géocache${copiedCount > 1 ? 's' : ''} copiée${copiedCount > 1 ? 's' : ''}`;
        }
        if (alreadyExistsCount > 0) {
            if (message) message += ', ';
            message += `${alreadyExistsCount} géocache${alreadyExistsCount > 1 ? 's' : ''} déjà présente${alreadyExistsCount > 1 ? 's' : ''} dans ${targetZoneName}`;
        }
        if (errorCount > 0) {
            if (message) message += ', ';
            message += `${errorCount} erreur${errorCount > 1 ? 's' : ''}`;
        }

        if (errorCount === 0) {
            this.messages.info(`Copie terminée : ${message}`);
        } else {
            this.messages.warn(`Copie partiellement réussie: ${message}`);
        }
    }

    protected async handleMoveSelected(geocacheIds: number[]): Promise<void> {
        this.moveSelectedDialog = { geocacheIds };
        this.update();
    }

    protected closeMoveSelectedDialog(): void {
        this.moveSelectedDialog = null;
        this.update();
    }

    /**
     * Gère l'application d'un plugin sur les géocaches sélectionnées
     */
    protected async handleApplyPluginSelected(geocacheIds: number[]): Promise<void> {
        if (!this.zoneId) {
            this.messages.warn('Zone active manquante');
            return;
        }

        try {
            // Récupérer les détails complets des géocaches sélectionnées : la liste
            // de zone n'embarque plus description ni hint, le flow Plugin les
            // demande explicitement via `/api/geocaches/batch?full=1`.
            const response = await this.geocachesService.getBatch<GeocacheDetailsResponse>(geocacheIds, { full: true });
            if (response.missing.length > 0) {
                this.messages.warn(`${response.missing.length} géocache${response.missing.length > 1 ? 's' : ''} introuvable${response.missing.length > 1 ? 's' : ''}`);
            }
            const selectedGeocaches = response.geocaches;
            if (selectedGeocaches.length === 0) {
                this.messages.warn('Aucune géocache sélectionnée');
                return;
            }

            // Ouvrir le widget batch via le WidgetManager
            const batchWidgetId = 'batch-plugin-executor-widget';
            
            try {
                // Créer ou récupérer le widget
                const widget = await this.widgetManager.getOrCreateWidget(batchWidgetId);
                
                // Préparer les données pour le widget
                const batchData = {
                    geocaches: selectedGeocaches.map(g => ({
                        id: g.id,
                        gc_code: g.gc_code,
                        name: g.name,
                        original_latitude: g.original_latitude,
                        original_longitude: g.original_longitude,
                        original_coordinates_raw: g.original_coordinates_raw,
                        coordinates: (g.latitude && g.longitude) ? {
                            latitude: g.latitude,
                            longitude: g.longitude,
                            coordinates_raw: g.coordinates_raw || `${g.latitude}, ${g.longitude}`
                        } : undefined,
                        description: g.description_raw,
                        hint: g.hints,
                        difficulty: g.difficulty,
                        terrain: g.terrain,
                        waypoints: g.waypoints || []
                    })),
                    zoneId: this.zoneId,
                    zoneName: this.zoneName
                };

                // Envoyer les données au widget via un événement personnalisé
                window.dispatchEvent(new CustomEvent('batch-executor-initialize', {
                    detail: batchData
                }));

                // Ajouter et activer le widget
                if (!widget.isAttached) {
                    this.shell.addWidget(widget, { area: 'main' });
                }
                this.shell.activateWidget(widget.id);

                
            } catch (widgetError) {
                console.error('[ZoneGeocachesWidget] Error opening batch widget:', widgetError);
                this.messages.error('Impossible d\'ouvrir l\'exécuteur de plugins batch');
            }
            
        } catch (error) {
            console.error('[ZoneGeocachesWidget] Error in handleApplyPluginSelected:', error);
            this.messages.error('Erreur lors de l\'application du plugin');
        }
    }

    protected async performMoveSelected(geocacheIds: number[], targetZoneId: number): Promise<void> {
        let movedCount = 0;
        let alreadyExistsCount = 0;
        let errorCount = 0;
        const targetZoneName = this.zones.find(z => z.id === targetZoneId)?.name || `Zone ${targetZoneId}`;

        // Fermer immédiatement le dialog : la barre de progression prend le relais
        this.closeMoveSelectedDialog();

        await this.runBulkWithProgress(geocacheIds, async geocacheId => {
            // Ignorer les ids absents des données actuelles
            const geocache = this.rows.find(g => g.id === geocacheId);
            if (!geocache) {
                return;
            }
            try {
                const result = await this.geocachesService.move(geocacheId, targetZoneId);
                if (result?.already_exists) {
                    alreadyExistsCount++;
                } else {
                    movedCount++;
                }
            } catch (e) {
                console.error(`Move error for geocache ${geocacheId}:`, e);
                errorCount++;
            }
        }, { title: `Déplacement · ${geocacheIds.length} cache${geocacheIds.length > 1 ? 's' : ''}`, errorCount: () => errorCount });

        await this.refreshZoneData();

        // Afficher le résultat
        let message = '';
        if (movedCount > 0) {
            message += `${movedCount} géocache${movedCount > 1 ? 's' : ''} déplacée${movedCount > 1 ? 's' : ''}`;
        }
        if (alreadyExistsCount > 0) {
            if (message) message += ', ';
            message += `${alreadyExistsCount} géocache${alreadyExistsCount > 1 ? 's' : ''} déjà présente${alreadyExistsCount > 1 ? 's' : ''} dans ${targetZoneName}`;
        }
        if (errorCount > 0) {
            if (message) message += ', ';
            message += `${errorCount} erreur${errorCount > 1 ? 's' : ''}`;
        }

        if (errorCount === 0) {
            this.messages.info(`Déplacement terminé : ${message}`);
        } else {
            this.messages.warn(`Déplacement partiellement réussi: ${message}`);
        }
    }

    protected async handleImportGpx(file: File, updateExisting: boolean, onProgress?: ImportProgressCallback): Promise<void> {
        const targetZoneId = await this.resolveWriteZoneId();
        if (targetZoneId === undefined) {
            return;
        }

        const controller = new AbortController();
        this.importAbortController = controller;
        const activity = activities.start(
            'Import GPX',
            this.zones.find(z => z.id === targetZoneId)?.name ?? this.zoneName,
            () => controller.abort()
        );
        try {
            this.isImporting = true;
            if (onProgress) {
                onProgress(0, 'Préparation de l\'import...');
            }

            const response = await this.geocachesService.importGpx(file, targetZoneId, updateExisting, controller.signal);
            const { lastMessage, hadError } = await this.consumeImportStream(
                response,
                (percent, message, extra) => {
                    activity.report(percent, message);
                    onProgress?.(percent, message, extra);
                }
            );
            if (hadError) {
                // Erreur déjà affichée : garder la dialog ouverte pour réessayer.
                activity.finish('error', 'Import incomplet');
                await this.refreshZoneData();
                return;
            }
            activity.finish('success', lastMessage || 'Import terminé');

            // Fermer la dialog et recharger les données
            this.showImportDialog = false;
            await this.refreshZoneData();
        } catch (e) {
            if ((e as { name?: string })?.name === 'AbortError') {
                activity.finish('cancelled', 'Import interrompu');
                this.messages.info('Import interrompu');
                onProgress?.(0, 'Import interrompu');
                await this.refreshZoneData();
            } else {
                console.error('Import GPX error', e);
                activity.finish('error', 'Erreur lors de l’import');
                this.messages.error(getErrorMessage(e, 'Erreur lors de l\'import du fichier GPX'));
                onProgress?.(0, 'Erreur lors de l\'import');
            }
        } finally {
            this.isImporting = false;
            this.importAbortController = undefined;
        }
    }

    protected cancelImport(): void {
        this.importAbortController?.abort();
    }

    protected async handleImportBookmarkList(bookmarkCode: string, updateExisting: boolean, onProgress?: ImportProgressCallback): Promise<void> {
        const targetZoneId = await this.resolveWriteZoneId();
        if (targetZoneId === undefined) {
            return;
        }

        const controller = new AbortController();
        this.importAbortController = controller;
        const activity = activities.start(
            'Import Bookmark List',
            this.zones.find(z => z.id === targetZoneId)?.name ?? this.zoneName,
            () => controller.abort()
        );
        this.isImporting = true;
        this.update();

        try {
            const response = await this.geocachesService.importBookmarkList(bookmarkCode, targetZoneId, updateExisting, controller.signal);
            const { lastMessage, hadError } = await this.consumeImportStream(
                response,
                (percent, message, extra) => {
                    activity.report(percent, message);
                    onProgress?.(percent, message, extra);
                }
            );
            if (hadError) {
                activity.finish('error', 'Import incomplet');
                await this.refreshZoneData();
                return;
            }
            activity.finish('success', lastMessage || 'Import terminé');

            this.showBookmarkListDialog = false;
            await this.refreshZoneData();
        } catch (e) {
            if ((e as { name?: string })?.name === 'AbortError') {
                activity.finish('cancelled', 'Import interrompu');
                this.messages.info('Import interrompu');
                onProgress?.(0, 'Import interrompu');
                await this.refreshZoneData();
            } else {
                console.error('Import bookmark list error', e);
                activity.finish('error', 'Erreur lors de l’import');
                this.messages.error(getErrorMessage(e, 'Erreur lors de l\'import de la liste de favoris'));
                onProgress?.(0, 'Erreur lors de l\'import');
            }
        } finally {
            this.isImporting = false;
            this.importAbortController = undefined;
        }
    }

    protected async handleImportPocketQuery(pqCode: string, updateExisting: boolean, onProgress?: ImportProgressCallback): Promise<void> {
        const targetZoneId = await this.resolveWriteZoneId();
        if (targetZoneId === undefined) {
            return;
        }

        const controller = new AbortController();
        this.importAbortController = controller;
        const activity = activities.start(
            'Import Pocket Query',
            this.zones.find(z => z.id === targetZoneId)?.name ?? this.zoneName,
            () => controller.abort()
        );
        this.isImporting = true;
        this.update();

        try {
            const response = await this.geocachesService.importPocketQuery(pqCode, targetZoneId, updateExisting, controller.signal);
            const { lastMessage, hadError } = await this.consumeImportStream(
                response,
                (percent, message, extra) => {
                    activity.report(percent, message);
                    onProgress?.(percent, message, extra);
                }
            );
            if (hadError) {
                activity.finish('error', 'Import incomplet');
                await this.refreshZoneData();
                return;
            }
            activity.finish('success', lastMessage || 'Import terminé');

            this.showPocketQueryDialog = false;
            await this.refreshZoneData();
        } catch (e) {
            if ((e as { name?: string })?.name === 'AbortError') {
                activity.finish('cancelled', 'Import interrompu');
                this.messages.info('Import interrompu');
                onProgress?.(0, 'Import interrompu');
                await this.refreshZoneData();
            } else {
                console.error('Import pocket query error', e);
                activity.finish('error', 'Erreur lors de l’import');
                this.messages.error(getErrorMessage(e, 'Erreur lors de l\'import de la pocket query'));
                onProgress?.(0, 'Erreur lors de l\'import');
            }
        } finally {
            this.isImporting = false;
            this.importAbortController = undefined;
        }
    }

    /**
     * Ouvre une carte centrée sur une géocache spécifique.
     * Méthode publique utilisée par les autres extensions.
     */
    public async openGeocacheMap(geocache: {
        id: number;
        gc_code: string;
        name: string;
        latitude: number;
        longitude: number;
        cache_type?: string;
        difficulty?: number;
        terrain?: number;
        found?: boolean;
        is_corrected?: boolean;
        original_latitude?: number;
        original_longitude?: number;
        waypoints?: any[];
    }): Promise<void> {
        try {

            // Ouvrir une carte spécifique pour cette géocache
            await this.mapWidgetFactory.openMapForGeocache(
                geocache.id,
                geocache.gc_code,
                geocache
            );
        } catch (error) {
            console.error('[ZoneGeocachesWidget] Erreur lors de l\'ouverture de la carte:', error);
            this.messages.error(`Erreur lors de l'ouverture de la carte pour ${geocache.gc_code}`);
        }
    }

    /**
     * Bouton « Carte » de l'en-tête : ouverture explicite — révèle la carte de
     * zone existante (où qu'elle soit, y compris dans la zone principale) ou la
     * crée sur le périmètre filtré courant (les lignes complètes en repli).
     */
    protected async handleOpenZoneMap(): Promise<void> {
        if (!this.zoneId || !this.zoneName) {
            return;
        }
        const existing = this.mapWidgetFactory.findMap(`geoapp-map-zone-${this.zoneId}`);
        if (existing) {
            await this.shell.activateWidget(existing.id);
            return;
        }
        const source = this.filteredMapRows ?? this.rows;
        const mapGeocaches = source
            .filter(gc => gc.latitude != null && gc.longitude != null)
            .map(gc => this.toMapGeocache(gc));
        this.lastMapGeocacheRefs = undefined;
        await this.mapWidgetFactory.openMapForZone(this.zoneId, this.zoneName, mapGeocaches);
    }

    protected async handleRowClick(geocache: Geocache): Promise<void> {
        try {
            // Ouvrir une carte spécifique pour cette géocache si elle a des coordonnées
            // et si le réglage « Ouverture des cartes » l'autorise pour les fiches.
            if (geocache.latitude !== null && geocache.latitude !== undefined && 
                geocache.longitude !== null && geocache.longitude !== undefined &&
                shouldOpenContextMap(this.mapOpening, 'geocache')) {
                

                // Ouvrir une carte spécifique pour cette géocache
                await this.mapWidgetFactory.openMapForGeocache(
                    geocache.id,
                    geocache.gc_code,
                    this.toMapGeocache(geocache)
                );
            }

            // Ouvrir les détails de la géocache
            await this.geocacheTabsManager.openGeocacheDetails({
                geocacheId: geocache.id,
                name: geocache.name
            });
        } catch (error) {
            console.error('Failed to open GeocacheDetailsWidget:', error);
            this.messages.error('Impossible d\'ouvrir les détails de la géocache');
        }
    }

    protected render(): React.ReactNode {
        return (
            <ZoneGeocachesView
                titleLabel={String(this.title.label || 'Geocaches')}
                zoneId={this.zoneId}
                mapOpening={this.mapOpening}
                onMapOpeningChange={mode => setMapOpening(mode)}
                onOpenZoneMap={() => void this.handleOpenZoneMap()}
                rows={this.rows}
                zones={this.zones}
                currentZoneId={this.zoneId}
                folderZones={this.folderZones}
                importZoneId={this.importZoneId}
                onImportZoneChange={this.handleImportZoneChange}
                tableVisibleColumnIds={this.tableVisibleColumnIds}
                tableSorting={this.tableSorting}
                appliedSearchQuery={this.appliedSearchQuery}
                onTableSortingChange={this.handleTableSortingChange}
                distanceOrigin={this.distanceOrigin}
                onSetDistanceOrigin={this.handleSetDistanceOrigin}
                onClearDistanceOrigin={this.handleClearDistanceOrigin}
                loading={this.loading}
                isImporting={this.isImporting}
                backendUrl={this.getBackendBaseUrl()}
                isAddingGeocache={this.isAddingGeocache}
                exportingGpx={this.exportingGpx}
                showImportDialog={this.showImportDialog}
                showBookmarkListDialog={this.showBookmarkListDialog}
                showPocketQueryDialog={this.showPocketQueryDialog}
                copySelectedDialog={this.copySelectedDialog}
                moveSelectedDialog={this.moveSelectedDialog}
                onSubmitAddGeocache={event => this.handleAddGeocacheSubmit(event)}
                onOpenImportDialog={() => this.openImportDialog()}
                onOpenBookmarkListDialog={() => this.openBookmarkListDialog()}
                onOpenPocketQueryDialog={() => this.openPocketQueryDialog()}
                onStartImportAround={() => this.startImportAroundWizard()}
                friendFinds={this.friendFinds}
                outingFlags={this.outingFlags}
                friendFindsProgress={this.friendFindsProgress}
                lastAnalysisSummary={this.lastAnalysisSummary}
                onCancelAnalyzeFriendFinds={this.cancelAnalyzeFriendFinds}
                friendScans={this.friendScans}
                outing={this.outing}
                outingRestored={this.outingRestored}
                onDismissOutingRestored={this.dismissOutingRestored}
                onEnterOutingMode={() => this.enterOutingMode(this.selectedGeocacheIds)}
                onExitOutingMode={this.exitOutingMode}
                accountFriends={this.accountFriends}
                friendsListLoading={this.friendsListLoading}
                friendsListError={this.friendsListError}
                onReloadFriends={this.reloadAccountFriends}
                activeFriends={this.activeFriends}
                onToggleActiveFriend={this.toggleActiveFriend}
                onSetActiveFriends={this.setActiveFriends}
                onAnalyzeActiveFriends={this.analyzeActiveFriends}
                onReplaceOutingCaches={this.replaceOutingCachesWithSelection}
                /* Appelée sans argument : le bouton du panneau la branche directement
                   sur son onClick, qui passerait sinon l'événement à la place des IDs. */
                onAddSelectionToOutingCaches={() => this.addSelectionToOutingCaches()}
                onRemoveSelectionFromOutingCaches={this.removeSelectionFromOutingCaches}
                onResetOutingCachesToZone={this.resetOutingCachesToZone}
                friendFilter={this.friendFilter}
                onFriendFilterChange={this.setFriendFilter}
                friendGroups={this.friendGroups}
                onApplyFriendGroup={this.applyFriendGroup}
                onSaveFriendGroup={this.saveFriendGroup}
                onDeleteFriendGroup={this.deleteFriendGroup}
                outingNames={this.zoneOutings?.outings.map(o => o.name) ?? []}
                onSwitchOuting={this.switchOuting}
                onSaveOutingAs={this.saveOutingAs}
                onDeleteOuting={this.deleteOuting}
                backendOffline={!this.apiClient.isBackendReachable()}
                onRetryConnection={this.retryBackendConnection}
                onExportOutingCsv={this.exportOutingCsv}
                showImportAroundDialog={this.importAroundDialogOpen}
                importAroundDialogInitialCenter={this.importAroundDialogInitialCenter}
                onImportAroundDialogImport={(req, onProgress) => this.handleImportAroundDialogImport(req, onProgress)}
                onCancelImportAroundDialog={() => this.closeImportAroundDialog()}
                onRowClick={geocache => this.handleRowClick(geocache)}
                onDeleteSelected={ids => this.handleDeleteSelected(ids)}
                onRefreshSelected={ids => this.handleRefreshSelected(ids)}
                onLogSelected={ids => this.openLogEditorForSelected(ids)}
                onCopySelected={ids => this.handleCopySelected(ids)}
                onMoveSelected={ids => this.handleMoveSelected(ids)}
                onApplyPluginSelected={ids => this.handleApplyPluginSelected(ids)}
                onAnalyzeWithAiSelected={ids => this.handleAnalyzeWithAiSelected(ids)}
                analyzingWithAi={this.analyzingWithAi}
                onStartOutingWithSelection={ids => this.enterOutingMode(ids)}
                onAddSelectionToOuting={ids => this.addSelectionToOutingCaches(ids)}
                onExportGpxSelected={ids => this.handleExportGpxSelected(ids)}
                onDelete={geocache => this.handleDelete(geocache.id, geocache.gc_code)}
                pendingDeleteIds={this.pendingDeleteIds}
                onRefresh={id => this.handleRefresh(id)}
                onMove={(geocache, targetZoneId) => this.handleMove(geocache, targetZoneId)}
                onCopy={(geocache, targetZoneId) => this.handleCopy(geocache, targetZoneId)}
                onImportAround={geocache => this.startImportAroundWizard({
                    type: 'geocache_id',
                    geocache_id: geocache.id,
                    gc_code: geocache.gc_code,
                    name: geocache.name,
                })}

                onTableVisibleColumnIdsChange={this.handleTableVisibleColumnIdsChange}
                onFilteredDataChange={geocaches => this.handleFilteredDataChange(geocaches)}
                onSelectionChange={geocacheIds => this.handleSelectionChange(geocacheIds)}
                selectedGeocacheIds={this.selectedGeocacheIds}
                onImportGpx={(file, updateExisting, onProgress) => this.handleImportGpx(file, updateExisting, onProgress)}
                onImportBookmarkList={(bookmarkCode, updateExisting, onProgress) => this.handleImportBookmarkList(bookmarkCode, updateExisting, onProgress)}
                onImportPocketQuery={(pqCode, updateExisting, onProgress) => this.handleImportPocketQuery(pqCode, updateExisting, onProgress)}
                onCancelImportDialog={() => this.closeImportDialog()}
                onCancelBookmarkListDialog={() => this.closeBookmarkListDialog()}
                onCancelPocketQueryDialog={() => this.closePocketQueryDialog()}
                onCancelImport={() => this.cancelImport()}
                onConfirmCopySelected={targetZoneId => this.performCopySelected(this.copySelectedDialog!.geocacheIds, targetZoneId)}
                onCancelCopySelected={() => this.closeCopySelectedDialog()}
                onConfirmMoveSelected={targetZoneId => this.performMoveSelected(this.moveSelectedDialog!.geocacheIds, targetZoneId)}
                onCancelMoveSelected={() => this.closeMoveSelectedDialog()}
            />
        );
    }
}
