import * as React from 'react';
import { injectable, inject } from '@theia/core/shared/inversify';
import { ReactWidget } from '@theia/core/lib/browser/widgets/react-widget';
import { ConfirmDialog, Dialog, SingleTextInputDialog } from '@theia/core/lib/browser';
import { MessageService } from '@theia/core';
import { PreferenceChange, PreferenceService } from '@theia/core/lib/common/preferences/preference-service';
import { PreferenceScope } from '@theia/core/lib/common/preferences/preference-scope';
import { ContextMenu, ContextMenuItem } from './context-menu';
import { MoveGeocacheDialog } from './move-geocache-dialog';
import { GeocacheIcon } from './geocache-icon';
import { GeocacheTabsManager } from './geocache-tabs-manager';
import { ZoneTabsManager } from './zone-tabs-manager';
import { ZonesService, ZoneDto } from './zones-service';
import { GeocachesService } from './geocaches-service';
import { GeoAppWidgetEventsService } from './geoapp-widget-events-service';
import { getErrorMessage } from './backend-api-client';
import { EmptyState, LoadingState, ErrorState } from './state-views';
import { SearchInput, IconButton, Badge, Button } from 'geoapp-ui';

import '../../src/browser/style/zones-tree.css';

type GeocacheDto = {
    id: number;
    gc_code: string;
    name: string;
    cache_type: string;
    difficulty: number;
    terrain: number;
    found: boolean;
    created_at?: string | null;
};

type GeocacheSortKey = 'gc_code' | 'name' | 'cache_type' | 'created_at';

interface GeocacheSortPreference {
    key: GeocacheSortKey;
    direction: ZoneSortDirection;
}

const GEOCACHE_SORT_KEY_PREFERENCE = 'geoApp.zones.geocacheSortKey';
const GEOCACHE_SORT_DIRECTION_PREFERENCE = 'geoApp.zones.geocacheSortDirection';
/** Affiche ou non la zone technique « Amis » dans l'arbre. */
const FRIENDS_ZONE_VISIBLE_PREFERENCE = 'geoApp.friends.zone.visible';
const DEFAULT_GEOCACHE_SORT: GeocacheSortPreference = { key: 'gc_code', direction: 'asc' };
const GEOCACHE_SORT_OPTIONS: Array<{ key: GeocacheSortKey; label: string }> = [
    { key: 'gc_code', label: 'Code GC' },
    { key: 'name', label: 'Titre de la cache' },
    { key: 'cache_type', label: 'Type de cache' },
    { key: 'created_at', label: 'Date d\'ajout' },
];

/** Type MIME du glisser-déposer interne d'une géocache (disponible dans dragover via dataTransfer.types). */
const GEOCACHE_DND_MIME = 'application/x-geoapp-geocache';

interface GeocacheNodeProps {
    geocache: GeocacheDto;
    zoneId: number;
    /** Identifiant de l'élément dans l'arbre (une zone rangée dans deux dossiers y apparaît deux fois). */
    itemId: string;
    domId: string;
    /** 2 sous une zone à la racine, 3 sous une zone rangée dans un dossier. */
    level: number;
    isFocused: boolean;
    onOpen: (geocache: GeocacheDto, itemId: string) => void;
    onContextMenu: (geocache: GeocacheDto, zoneId: number, event: React.MouseEvent) => void;
    onDragStart: (geocache: GeocacheDto, zoneId: number, event: React.DragEvent) => void;
    onDragEnd: () => void;
}

/**
 * Nœud "géocache" mémoïsé: ne se re-rend que si sa géocache, son focus ou sa
 * zone changent. Les callbacks passés par le widget sont stables (champs liés),
 * donc la comparaison superficielle de React.memo suffit à éviter les rendus
 * inutiles (et notamment le re-rendu de l'icône SVG) lors des mises à jour de
 * l'arbre qui ne concernent pas ce nœud (navigation clavier, survol d'une autre
 * zone, etc.).
 */
const GeocacheNode = React.memo<GeocacheNodeProps>(({
    geocache, zoneId, itemId, domId, level, isFocused, onOpen, onContextMenu, onDragStart, onDragEnd,
}) => (
    <div
        id={domId}
        role='treeitem'
        aria-level={level}
        aria-selected={isFocused}
        aria-label={`${geocache.gc_code} ${geocache.name}, difficulté ${geocache.difficulty}, terrain ${geocache.terrain}${geocache.found ? ', trouvée' : ''}`}
        className={`geocache-node${isFocused ? ' geocache-node--focused' : ''}`}
        draggable={true}
        onDragStart={(e) => onDragStart(geocache, zoneId, e)}
        onDragEnd={() => onDragEnd()}
        onClick={() => onOpen(geocache, itemId)}
        onContextMenu={(e) => onContextMenu(geocache, zoneId, e)}
        title={`${geocache.gc_code} - ${geocache.name}\nD${geocache.difficulty} T${geocache.terrain}`}
    >
        {/* Icône type de cache */}
        <span style={{ marginRight: 6, display: 'inline-flex', alignItems: 'center' }}>
            <GeocacheIcon type={geocache.cache_type} size={16} />
        </span>

        {/* Code GC */}
        <span style={{ fontWeight: 600, marginRight: 6, color: 'var(--theia-textLink-foreground)' }}>
            {geocache.gc_code}
        </span>

        {/* Nom de la cache */}
        <span style={{
            flex: 1,
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            whiteSpace: 'nowrap',
            opacity: 0.9,
        }}>
            {geocache.name}
        </span>

        {/* Indicateur "trouvée" */}
        {geocache.found && (
            <span style={{ marginLeft: 4, fontSize: '0.9em' }} title='Trouvée'>
                ✓
            </span>
        )}
    </div>
));
GeocacheNode.displayName = 'GeocacheNode';

type ZoneSortKey =
    | 'name'
    | 'created_at'
    | 'geocaches_count'
    | 'latest_geocache_created_at'
    | 'latest_resolution_updated_at';

type ZoneSortDirection = 'asc' | 'desc';

interface ZoneSortPreference {
    key: ZoneSortKey;
    direction: ZoneSortDirection;
}

const ZONE_SORT_PREFERENCE_KEY = 'geoApp.zones.sort';
const DEFAULT_ZONE_SORT: ZoneSortPreference = { key: 'name', direction: 'asc' };
const ZONE_SORT_OPTIONS: Array<{ key: ZoneSortKey; label: string }> = [
    { key: 'name', label: 'Nom' },
    { key: 'created_at', label: 'Création' },
    { key: 'geocaches_count', label: 'Nombre de caches' },
    { key: 'latest_geocache_created_at', label: 'Dernière cache ajoutée' },
    { key: 'latest_resolution_updated_at', label: 'Dernière résolution' },
];

/** Élément visible de l'arbre : un dossier, une zone (à la racine ou dans un dossier) ou une géocache. */
interface TreeItem {
    itemId: string;
    kind: 'folder' | 'zone' | 'geocache';
    /** Le dossier ou la zone de la ligne ; pour une géocache, sa zone. */
    zone: ZoneDto;
    geocache?: GeocacheDto;
    parentItemId?: string;
}

@injectable()
export class ZonesTreeWidget extends ReactWidget {
    static readonly ID = 'zones.tree.widget';

    /** Zones **et dossiers** (`is_folder`), tels que renvoyés par le backend. */
    protected zones: ZoneDto[] = [];
    protected activeZoneId: number | undefined;
    protected expandedZones: Set<number> = new Set();
    protected zoneGeocaches: Map<number, GeocacheDto[]> = new Map();
    protected loadingZones: Set<number> = new Set();
    protected contextMenu: { items: ContextMenuItem[]; x: number; y: number } | null = null;
    protected moveDialog: { geocache: GeocacheDto; zoneId: number } | null = null;
    protected copyDialog: { geocache: GeocacheDto; zoneId: number } | null = null;
    protected mergeDialog: { zone: ZoneDto } | null = null;
    protected zoneSort: ZoneSortPreference = { ...DEFAULT_ZONE_SORT };
    protected geocacheSort: GeocacheSortPreference = { ...DEFAULT_GEOCACHE_SORT };
    /** Élément actuellement "actif" pour la navigation clavier (aria-activedescendant). */
    protected activeItemId: string | undefined;
    /** Formulaire d'ajout de zone: champ description déplié (replié par défaut pour gagner de la place). */
    protected zoneFormExpanded = false;
    /** Formulaire « nouvelle zone » ouvert (replié par défaut quand des zones existent). */
    private addFormVisible = false;
    /** Filtre texte de l'arbre (correspondance insensible aux diacritiques). */
    private zoneFilter = '';
    /** État du dernier chargement : pilote LoadingState / ErrorState. */
    private treeStatus: 'loading' | 'ready' | 'error' = 'loading';
    private readonly searchInputRef = React.createRef<HTMLInputElement>();
    private readonly treeNodeRef = React.createRef<HTMLDivElement>();
    /** Vrai quand l'arbre a le focus clavier (pour n'afficher l'anneau de focus qu'alors). */
    protected treeFocused = false;
    /** Géocache en cours de glisser-déposer (avec sa zone source), ou null. */
    protected draggingGeocache: { geocache: GeocacheDto; sourceZoneId: number } | null = null;
    /** Zone actuellement survolée comme cible de dépôt (pour la mise en surbrillance). */
    protected dropTargetZoneId: number | undefined;
    /** Timer de désambiguïsation simple-clic (déplier) vs double-clic (ouvrir) sur une zone. */
    private zoneClickTimer: number | undefined;
    private static readonly ZONE_CLICK_DELAY_MS = 250;
    /** Timer du debounce de `refreshExpandedZones` déclenché par `onDidChangeGeocache`. */
    private refreshExpandedZonesDebounceTimer: number | undefined;
    /** Caches de tri: évitent de re-trier à chaque rendu / frappe clavier tant que les données et le tri ne changent pas. */
    private sortedZonesCache?: { source: ZoneDto[]; key: ZoneSortKey; direction: ZoneSortDirection; result: ZoneDto[] };
    private readonly sortedGeocachesCache = new WeakMap<GeocacheDto[], { key: GeocacheSortKey; direction: ZoneSortDirection; result: GeocacheDto[] }>();
    /** Horodatage du dernier rafraîchissement réussi (pour le TTL de re-fetch à l'affichage). */
    private lastRefreshAt = 0;
    private static readonly REFRESH_ON_SHOW_TTL_MS = 30_000;
    protected readonly zoneNameCollator = new Intl.Collator(undefined, { sensitivity: 'base', numeric: true });
    /** Vrai pendant que CE widget émet requestZonesRefresh, pour ignorer son propre événement. */
    private selfTriggeringZonesRefresh = false;

    // Callbacks stables passés à GeocacheNode (mémoïsé) — définis une fois par
    // instance pour que la comparaison superficielle de React.memo fonctionne.
    protected readonly handleGeocacheOpen = (geocache: GeocacheDto, itemId: string): void => {
        this.setActiveItem(itemId, { scroll: false });
        void this.openGeocacheDetails(geocache);
    };
    protected readonly handleGeocacheContextMenu = (geocache: GeocacheDto, zoneId: number, event: React.MouseEvent): void => {
        this.showGeocacheContextMenu(geocache, zoneId, event);
    };
    protected readonly handleGeocacheDragStartBound = (geocache: GeocacheDto, zoneId: number, event: React.DragEvent): void => {
        this.onGeocacheDragStart(geocache, zoneId, event);
    };
    protected readonly handleGeocacheDragEndBound = (): void => {
        this.onGeocacheDragEnd();
    };

    protected readonly handleGeocacheLogSubmitted = (event: CustomEvent<{ geocacheId: number; found?: boolean }>): void => {
        const detail = event?.detail;
        const geocacheId = detail?.geocacheId;
        const found = detail?.found;
        if (typeof geocacheId !== 'number' || found !== true) {
            return;
        }

        let changed = false;
        for (const [zoneId, geocaches] of this.zoneGeocaches.entries()) {
            if (!geocaches || geocaches.length === 0) {
                continue;
            }
            const idx = geocaches.findIndex(g => g.id === geocacheId);
            if (idx < 0) {
                continue;
            }
            const current = geocaches[idx];
            if (current?.found === true) {
                continue;
            }
            const next = { ...current, found: true };
            this.zoneGeocaches.set(zoneId, [...geocaches.slice(0, idx), next, ...geocaches.slice(idx + 1)]);
            changed = true;
        }

        if (changed) {
            this.update();
        }
    };

    constructor(
        @inject(GeocacheTabsManager) protected readonly geocacheTabsManager: GeocacheTabsManager,
        @inject(ZoneTabsManager) protected readonly zoneTabsManager: ZoneTabsManager,
        @inject(MessageService) protected readonly messages: MessageService,
        @inject(PreferenceService) protected readonly preferenceService: PreferenceService,
        @inject(ZonesService) protected readonly zonesService: ZonesService,
        @inject(GeocachesService) protected readonly geocachesService: GeocachesService,
        @inject(GeoAppWidgetEventsService) protected readonly widgetEventsService: GeoAppWidgetEventsService,
    ) {
        super();
        this.id = ZonesTreeWidget.ID;
        this.title.closable = true;
        this.title.label = 'Zones';
        this.title.caption = 'Zones';
        this.title.iconClass = 'fa fa-map-marker';
        this.addClass('theia-zones-tree-widget');
        this.zoneSort = this.readZoneSortPreference();
        this.geocacheSort = this.readGeocacheSortPreference();
        this.toDispose.push(this.preferenceService.onPreferenceChanged(event => this.handlePreferenceChanged(event)));
        this.toDispose.push(this.widgetEventsService.onDidRequestZonesRefresh(() => {
            if (this.selfTriggeringZonesRefresh) {
                return;
            }
            void this.refreshExpandedZones();
        }));
        // Debounce : un envoi de logs en lot émet un événement par géocache,
        // on ne recharge les zones dépliées qu'une fois la rafale terminée.
        this.toDispose.push(this.widgetEventsService.onDidChangeGeocache(() => {
            this.scheduleRefreshExpandedZones();
        }));
    }

    protected readZoneSortPreference(): ZoneSortPreference {
        const raw = this.preferenceService.get<unknown>(ZONE_SORT_PREFERENCE_KEY, DEFAULT_ZONE_SORT);
        return this.normalizeZoneSortPreference(raw);
    }

    protected normalizeZoneSortPreference(raw: unknown): ZoneSortPreference {
        if (!raw || typeof raw !== 'object') {
            return { ...DEFAULT_ZONE_SORT };
        }

        const candidate = raw as Partial<ZoneSortPreference>;
        return {
            key: this.isZoneSortKey(candidate.key) ? candidate.key : DEFAULT_ZONE_SORT.key,
            direction: candidate.direction === 'desc' ? 'desc' : 'asc',
        };
    }

    protected isZoneSortKey(value: unknown): value is ZoneSortKey {
        return typeof value === 'string' && ZONE_SORT_OPTIONS.some(option => option.key === value);
    }

    protected readGeocacheSortPreference(): GeocacheSortPreference {
        const key = this.preferenceService.get<unknown>(GEOCACHE_SORT_KEY_PREFERENCE, DEFAULT_GEOCACHE_SORT.key);
        const direction = this.preferenceService.get<unknown>(GEOCACHE_SORT_DIRECTION_PREFERENCE, DEFAULT_GEOCACHE_SORT.direction);
        return {
            key: this.isGeocacheSortKey(key) ? key : DEFAULT_GEOCACHE_SORT.key,
            direction: direction === 'desc' ? 'desc' : 'asc',
        };
    }

    protected isGeocacheSortKey(value: unknown): value is GeocacheSortKey {
        return typeof value === 'string' && GEOCACHE_SORT_OPTIONS.some(option => option.key === value);
    }

    protected setGeocacheSort(nextSort: Partial<GeocacheSortPreference>): void {
        const next: GeocacheSortPreference = {
            key: this.isGeocacheSortKey(nextSort.key) ? nextSort.key : this.geocacheSort.key,
            direction: nextSort.direction === 'asc' || nextSort.direction === 'desc'
                ? nextSort.direction
                : this.geocacheSort.direction,
        };
        if (next.key === this.geocacheSort.key && next.direction === this.geocacheSort.direction) {
            return;
        }

        this.geocacheSort = next;
        this.update();
        void this.preferenceService.set(GEOCACHE_SORT_KEY_PREFERENCE, next.key, PreferenceScope.User)
            .catch(error => console.warn('[ZonesTreeWidget] Failed to persist geocache sort key', error));
        void this.preferenceService.set(GEOCACHE_SORT_DIRECTION_PREFERENCE, next.direction, PreferenceScope.User)
            .catch(error => console.warn('[ZonesTreeWidget] Failed to persist geocache sort direction', error));
    }

    protected handlePreferenceChanged(event: PreferenceChange): void {
        if (event.preferenceName === ZONE_SORT_PREFERENCE_KEY) {
            this.zoneSort = this.readZoneSortPreference();
            this.update();
            return;
        }
        if (event.preferenceName === GEOCACHE_SORT_KEY_PREFERENCE
            || event.preferenceName === GEOCACHE_SORT_DIRECTION_PREFERENCE) {
            this.geocacheSort = this.readGeocacheSortPreference();
            this.update();
            return;
        }
        // Afficher ou masquer la zone « Amis » change la liste elle-même : il
        // faut la redemander au backend, pas seulement redessiner.
        if (event.preferenceName === FRIENDS_ZONE_VISIBLE_PREFERENCE) {
            void this.refresh();
        }
    }

    protected setZoneSort(nextSort: Partial<ZoneSortPreference>): void {
        const next = this.normalizeZoneSortPreference({
            ...this.zoneSort,
            ...nextSort,
        });
        if (next.key === this.zoneSort.key && next.direction === this.zoneSort.direction) {
            return;
        }

        this.zoneSort = next;
        this.update();
        void this.preferenceService.set(ZONE_SORT_PREFERENCE_KEY, next, PreferenceScope.User)
            .catch(error => console.warn('[ZonesTreeWidget] Failed to persist zone sort preference', error));
    }

    protected toggleZoneSortDirection(): void {
        this.setZoneSort({ direction: this.zoneSort.direction === 'asc' ? 'desc' : 'asc' });
    }

    onAfterAttach(msg: any): void {
        super.onAfterAttach(msg);
        if (typeof window !== 'undefined') {
            window.addEventListener('geoapp-geocache-log-submitted', this.handleGeocacheLogSubmitted as EventListener);
        }
        this.refresh();
    }

    protected onBeforeDetach(msg: any): void {
        if (typeof window !== 'undefined') {
            window.removeEventListener('geoapp-geocache-log-submitted', this.handleGeocacheLogSubmitted as EventListener);
        }
        if (this.zoneClickTimer !== undefined) {
            window.clearTimeout(this.zoneClickTimer);
            this.zoneClickTimer = undefined;
        }
        if (this.refreshExpandedZonesDebounceTimer !== undefined) {
            window.clearTimeout(this.refreshExpandedZonesDebounceTimer);
            this.refreshExpandedZonesDebounceTimer = undefined;
        }
        super.onBeforeDetach(msg);
    }

    protected onAfterShow(msg: any): void {
        super.onAfterShow(msg);
        // Rafraîchit les données à la ré-ouverture du panneau si elles sont périmées,
        // pour refléter les changements survenus ailleurs pendant qu'il était masqué.
        if (this.lastRefreshAt > 0
            && Date.now() - this.lastRefreshAt > ZonesTreeWidget.REFRESH_ON_SHOW_TTL_MS) {
            void this.refreshExpandedZones();
        }
    }

    public async refresh(): Promise<void> {
        try {
            // La zone technique « Amis » n'apparaît que si l'utilisateur l'a
            // demandée : elle peut contenir des centaines de caches importées
            // pour la carte, qui ne sont pas un projet à afficher dans l'arbre.
            const includeHidden = this.preferenceService.get<boolean>('geoApp.friends.zone.visible', false);
            const [zones, activeZone] = await Promise.all([
                this.zonesService.list<ZoneDto>(includeHidden, true),
                this.zonesService.getActiveZone()
            ]);
            this.zones = zones;
            this.activeZoneId = typeof activeZone?.id === 'number' ? activeZone.id : undefined;
            this.lastRefreshAt = Date.now();
            this.treeStatus = 'ready';

            this.update();
        } catch (e) {
            console.error('Zones: fetch error', e);
            this.treeStatus = 'error';
            this.update();
            // Les lignes déjà connues restent affichées : une seule notification
            // suffit alors ; à vide, l'ErrorState avec « Réessayer » informe.
            if (this.zones.length > 0) {
                this.messages.error(getErrorMessage(e, 'Erreur lors du chargement des zones'));
            }
        }
    }

    protected getSortedZones(): ZoneDto[] {
        const cache = this.sortedZonesCache;
        if (cache
            && cache.source === this.zones
            && cache.key === this.zoneSort.key
            && cache.direction === this.zoneSort.direction) {
            return cache.result;
        }
        const result = [...this.zones].sort((a, b) => this.compareZones(a, b));
        this.sortedZonesCache = {
            source: this.zones,
            key: this.zoneSort.key,
            direction: this.zoneSort.direction,
            result,
        };
        return result;
    }

    /** Les vraies zones (cibles de déplacement, de copie, de fusion), triées. */
    protected getSortedPlainZones(): ZoneDto[] {
        return this.getSortedZones().filter(zone => !zone.is_folder);
    }

    protected getSortedFolders(): ZoneDto[] {
        return this.getSortedZones().filter(zone => zone.is_folder);
    }

    /** Racine de l'arbre : les dossiers, puis les zones qui ne sont rangées dans aucun. */
    protected getRootZones(): ZoneDto[] {
        const folderIds = new Set(this.zones.filter(zone => zone.is_folder).map(zone => zone.id));
        const isFiled = (zone: ZoneDto): boolean => (zone.folder_ids ?? []).some(id => folderIds.has(id));
        return [
            ...this.getSortedFolders(),
            ...this.getSortedPlainZones().filter(zone => !isFiled(zone)),
        ];
    }

    /** Correspondance insensible à la casse et aux diacritiques. */
    private fold(text: string): string {
        return text.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
    }

    /**
     * Racines affichées : filtrées à plat (une fois, zones rangées incluses)
     * quand une recherche est en cours ; l'arborescence sinon.
     */
    private visibleRoots(): ZoneDto[] {
        const text = this.fold(this.zoneFilter.trim());
        if (!text) {
            return this.getRootZones();
        }
        const matches = this.getSortedZones().filter(z => this.fold(z.name).includes(text));
        // Une zone rangée dont le dossier (déplié) matche aussi serait rendue
        // deux fois : à plat et sous le dossier. Le dossier gagne.
        const filedInExpandedMatch = new Set<number>();
        for (const folder of matches) {
            if (folder.is_folder && this.expandedZones.has(folder.id)) {
                for (const id of folder.zone_ids ?? []) {
                    filedInExpandedMatch.add(id);
                }
            }
        }
        return matches.filter(z => z.is_folder || !filedInExpandedMatch.has(z.id));
    }

    private setZoneFilter(value: string): void {
        if (value === this.zoneFilter) {
            return;
        }
        this.zoneFilter = value;
        // L'élément actif peut avoir disparu de la liste filtrée.
        this.activeItemId = undefined;
        this.update();
    }

    /** Zones d'un dossier, dans l'ordre de tri courant (une zone masquée en est absente). */
    protected getFolderZones(folder: ZoneDto): ZoneDto[] {
        const memberIds = new Set(folder.zone_ids ?? []);
        return this.getSortedPlainZones().filter(zone => memberIds.has(zone.id));
    }

    protected compareZones(a: ZoneDto, b: ZoneDto): number {
        const direction = this.zoneSort.direction === 'asc' ? 1 : -1;
        if (this.zoneSort.key === 'name') {
            return (this.compareZoneNames(a, b) * direction) || (a.id - b.id);
        }

        const aValue = this.getZoneSortNumber(a, this.zoneSort.key);
        const bValue = this.getZoneSortNumber(b, this.zoneSort.key);

        if (aValue === undefined && bValue === undefined) {
            return this.compareZoneNames(a, b) || (a.id - b.id);
        }
        if (aValue === undefined) {
            return 1;
        }
        if (bValue === undefined) {
            return -1;
        }
        if (aValue !== bValue) {
            return (aValue - bValue) * direction;
        }
        return this.compareZoneNames(a, b) || (a.id - b.id);
    }

    protected compareZoneNames(a: ZoneDto, b: ZoneDto): number {
        return this.zoneNameCollator.compare(a.name || '', b.name || '');
    }

    protected getZoneSortNumber(zone: ZoneDto, key: ZoneSortKey): number | undefined {
        switch (key) {
            case 'created_at':
                return this.getDateTimestamp(zone.created_at);
            case 'geocaches_count':
                return Number(zone.geocaches_count ?? 0);
            case 'latest_geocache_created_at':
                return this.getDateTimestamp(zone.latest_geocache_created_at);
            case 'latest_resolution_updated_at':
                return this.getDateTimestamp(zone.latest_resolution_updated_at);
            default:
                return undefined;
        }
    }

    protected getDateTimestamp(value: string | null | undefined): number | undefined {
        if (!value) {
            return undefined;
        }
        const timestamp = Date.parse(value);
        return Number.isFinite(timestamp) ? timestamp : undefined;
    }

    protected getSortedGeocaches(geocaches: GeocacheDto[]): GeocacheDto[] {
        const cached = this.sortedGeocachesCache.get(geocaches);
        if (cached && cached.key === this.geocacheSort.key && cached.direction === this.geocacheSort.direction) {
            return cached.result;
        }
        const { key, direction } = this.geocacheSort;
        const sign = direction === 'asc' ? 1 : -1;

        const getText = (geocache: GeocacheDto): string => {
            switch (key) {
                case 'name':
                    return geocache.name || '';
                case 'cache_type':
                    return geocache.cache_type || '';
                default:
                    return geocache.gc_code || '';
            }
        };

        const result = [...geocaches].sort((a, b) => {
            let comparison = 0;
            if (key === 'created_at') {
                const aTime = this.getDateTimestamp(a.created_at);
                const bTime = this.getDateTimestamp(b.created_at);
                // Les caches sans date connue sont toujours reléguées en fin de liste.
                if (aTime === undefined && bTime === undefined) {
                    comparison = 0;
                } else if (aTime === undefined) {
                    return 1;
                } else if (bTime === undefined) {
                    return -1;
                } else {
                    comparison = aTime - bTime;
                }
            } else {
                comparison = this.zoneNameCollator.compare(getText(a), getText(b));
            }

            if (comparison !== 0) {
                return comparison * sign;
            }
            // Départage stable: code GC puis id.
            return this.zoneNameCollator.compare(a.gc_code || '', b.gc_code || '') || (a.id - b.id);
        });
        this.sortedGeocachesCache.set(geocaches, { key, direction, result });
        return result;
    }

    protected async loadGeocachesForZone(zoneId: number, options: { force?: boolean } = {}): Promise<void> {
        // Un dossier déplié montre ses zones, pas des géocaches : rien à charger.
        if (this.zones.find(zone => zone.id === zoneId)?.is_folder) {
            return;
        }
        const alreadyLoaded = this.zoneGeocaches.has(zoneId);
        if (alreadyLoaded && !options.force) {
            return; // Déjà en cache
        }

        // Spinner uniquement au premier chargement: lors d'un rafraîchissement
        // d'une zone déjà affichée, on conserve l'ancienne liste jusqu'à l'arrivée
        // des données fraîches (pas de flash "Chargement...").
        if (!alreadyLoaded) {
            this.loadingZones.add(zoneId);
            this.update();
        }

        try {
            const geocaches = await this.zonesService.listGeocachesTree<GeocacheDto>(zoneId);
            this.zoneGeocaches.set(zoneId, geocaches);
        } catch (e) {
            console.error('[ZonesTreeWidget] Failed to load geocaches for zone', zoneId, e);
            this.messages.error('Erreur lors du chargement des géocaches');
        } finally {
            this.loadingZones.delete(zoneId);
            this.update();
        }
    }

    protected async toggleZone(zoneId: number): Promise<void> {
        if (this.expandedZones.has(zoneId)) {
            this.expandedZones.delete(zoneId);
        } else {
            this.expandedZones.add(zoneId);
            await this.loadGeocachesForZone(zoneId);
        }
        this.update();
    }

    /**
     * Simple-clic sur une ligne de zone: déplie/replie (modèle "dossier").
     * Temporisé pour laisser une chance à un double-clic (= ouvrir le tableau)
     * sans déclencher un dépli/repli — et donc sans chargement réseau inutile.
     */
    protected onZoneRowClick(zone: ZoneDto): void {
        if (this.zoneClickTimer !== undefined) {
            // Un clic est déjà en attente (2e clic d'un double-clic): ne rien faire.
            return;
        }
        this.zoneClickTimer = window.setTimeout(() => {
            this.zoneClickTimer = undefined;
            if (this.hasChildren(zone)) {
                void this.toggleZone(zone.id);
            }
        }, ZonesTreeWidget.ZONE_CLICK_DELAY_MS);
    }

    /** Double-clic sur une ligne de zone: ouvre le tableau (annule le dépli en attente). */
    protected onZoneRowDoubleClick(zone: ZoneDto): void {
        if (this.zoneClickTimer !== undefined) {
            window.clearTimeout(this.zoneClickTimer);
            this.zoneClickTimer = undefined;
        }
        void this.openZoneTable(zone);
    }

    protected async openZoneTable(zone: ZoneDto): Promise<void> {
        try {
            await this.zonesService.setActiveZone(zone.id);
            this.activeZoneId = zone.id;
            this.update();
            await this.zoneTabsManager.openZone({ zoneId: zone.id, zoneName: zone.name });
        } catch (error) {
            console.error('Failed to open ZoneGeocachesWidget:', error);
            this.messages.error(getErrorMessage(error, 'Impossible d\'ouvrir le tableau de la zone'));
        }
    }

    protected async openGeocacheDetails(geocache: GeocacheDto): Promise<void> {
        try {
            await this.geocacheTabsManager.openGeocacheDetails({
                geocacheId: geocache.id,
                name: geocache.name
            });
        } catch (error) {
            console.error('Failed to open GeocacheDetailsWidget:', error);
            this.messages.error('Impossible d\'ouvrir les détails de la géocache');
        }
    }

    /** Un dossier se déplie sur ses zones, une zone sur ses géocaches. */
    protected hasChildren(zone: ZoneDto): boolean {
        return zone.is_folder ? this.getFolderZones(zone).length > 0 : (zone.geocaches_count ?? 0) > 0;
    }

    protected async deleteZone(zone: ZoneDto): Promise<void> {
        const count = zone.geocaches_count ?? 0;
        const msg = zone.is_folder
            ? `Voulez-vous vraiment supprimer le dossier "${zone.name}" ? Ses zones et leurs géocaches sont conservées.`
            : count > 0
            ? `Voulez-vous vraiment supprimer la zone "${zone.name}" et ses ${count} géocache${count > 1 ? 's' : ''} ? Cette action est irréversible.`
            : `Voulez-vous vraiment supprimer la zone "${zone.name}" ?`;
        const dialog = new ConfirmDialog({
            title: zone.is_folder ? 'Supprimer le dossier' : 'Supprimer la zone',
            msg,
            ok: Dialog.OK,
            cancel: Dialog.CANCEL
        });

        const confirmed = await dialog.open();
        if (!confirmed) {
            return;
        }

        try {
            await this.zonesService.delete(zone.id);

            if (this.activeZoneId === zone.id) {
                await this.zonesService.setActiveZone(null);
                this.activeZoneId = undefined;
            }

            // Nettoyer les données de la zone supprimée
            this.expandedZones.delete(zone.id);
            this.zoneGeocaches.delete(zone.id);
            await this.refresh();
            this.widgetEventsService.notifyZoneListChanged();
            this.messages.info(zone.is_folder ? `Dossier "${zone.name}" supprimé` : `Zone "${zone.name}" supprimée`);
        } catch (e) {
            console.error('Zones: delete error', e);
            this.messages.error(getErrorMessage(e, 'Erreur lors de la suppression de la zone'));
        }
    }

    protected async renameZone(zone: ZoneDto): Promise<void> {
        const nextName = await this.openZoneNameDialog({
            title: zone.is_folder ? 'Renommer le dossier' : 'Renommer la zone',
            initialValue: zone.name,
            confirmButtonLabel: 'Renommer',
            currentZoneId: zone.id,
            placeholder: zone.is_folder ? 'Nom du dossier' : undefined
        });
        if (!nextName || nextName === zone.name) {
            return;
        }

        try {
            const updated = await this.zonesService.update(zone.id, {
                name: nextName,
                description: zone.description || ''
            });
            if (this.activeZoneId === zone.id) {
                await this.zoneTabsManager.openZone({ zoneId: updated.id, zoneName: updated.name });
            }
            await this.refresh();
            this.widgetEventsService.notifyZoneListChanged();
            this.messages.info(`${zone.is_folder ? 'Dossier' : 'Zone'} "${zone.name}" renommé${zone.is_folder ? '' : 'e'} en "${updated.name}"`);
        } catch (e) {
            console.error('Zones: rename error', e);
            this.messages.error(getErrorMessage(e, 'Erreur lors du renommage de la zone'));
        }
    }

    protected async duplicateZone(zone: ZoneDto): Promise<void> {
        const defaultName = `${zone.name} (copie)`;
        const name = await this.openZoneNameDialog({
            title: 'Dupliquer la zone',
            initialValue: defaultName,
            confirmButtonLabel: 'Dupliquer'
        });
        if (!name) {
            return;
        }

        try {
            const duplicated = await this.zonesService.duplicate(zone.id, {
                name,
                description: zone.description || ''
            });
            await this.refresh();
            this.widgetEventsService.notifyZoneListChanged();
            this.messages.info(`Zone "${zone.name}" dupliquée en "${duplicated.name}"`);
        } catch (e) {
            console.error('Zones: duplicate error', e);
            this.messages.error(getErrorMessage(e, 'Erreur lors de la duplication de la zone'));
        }
    }

    protected async mergeZone(sourceZone: ZoneDto, targetZoneId: number): Promise<void> {
        const targetZone = this.zones.find(zone => zone.id === targetZoneId);
        const dialog = new ConfirmDialog({
            title: 'Fusionner la zone',
            msg: `Fusionner la zone "${sourceZone.name}" dans "${targetZone?.name || targetZoneId}" ? Les géocaches uniques seront déplacées, les doublons déjà présents dans la cible seront conservés dans la cible, puis la zone source sera supprimée.`,
            ok: 'Fusionner',
            cancel: Dialog.CANCEL
        });

        const confirmed = await dialog.open();
        if (!confirmed) {
            return;
        }

        try {
            const result = await this.zonesService.merge<{
                moved_count?: number;
                duplicate_count?: number;
            }>(sourceZone.id, { target_zone_id: targetZoneId });
            this.expandedZones.delete(sourceZone.id);
            this.zoneGeocaches.delete(sourceZone.id);
            if (this.activeZoneId === sourceZone.id) {
                this.activeZoneId = targetZoneId;
            }
            // La zone source est supprimée: seule la cible doit être rechargée.
            await this.refreshExpandedZones([targetZoneId]);
            this.widgetEventsService.notifyZoneListChanged();
            this.messages.info(`Zone "${sourceZone.name}" fusionnée (${result.moved_count ?? 0} déplacée(s), ${result.duplicate_count ?? 0} doublon(s)).`);
        } catch (e) {
            console.error('Zones: merge error', e);
            this.messages.error(getErrorMessage(e, 'Erreur lors de la fusion de la zone'));
        }
    }

    protected async openZoneNameDialog(options: {
        title: string;
        initialValue: string;
        confirmButtonLabel: string;
        currentZoneId?: number;
        placeholder?: string;
    }): Promise<string | undefined> {
        const dialog = new SingleTextInputDialog({
            title: options.title,
            initialValue: options.initialValue,
            placeholder: options.placeholder ?? 'Nom de la zone',
            confirmButtonLabel: options.confirmButtonLabel,
            validate: input => {
                const name = input.trim();
                if (!name) {
                    return 'Le nom est requis';
                }
                // Zones et dossiers partagent le même espace de noms.
                const duplicate = this.zones.find(z =>
                    z.id !== options.currentZoneId
                    && z.name.trim().toLocaleLowerCase() === name.toLocaleLowerCase()
                );
                if (duplicate) {
                    return `${duplicate.is_folder ? 'Un dossier nommé' : 'Une zone nommée'} "${name}" existe déjà`;
                }
                return '';
            }
        });

        return (await dialog.open())?.trim();
    }

    // ---- Dossiers ----

    /**
     * Crée un dossier, en y rangeant `firstZone` le cas échéant. Sans nom fourni
     * (champ « Nouvelle zone » vide), le demande.
     */
    protected async createFolder(name?: string, firstZone?: ZoneDto): Promise<void> {
        const folderName = name?.trim() || await this.openZoneNameDialog({
            title: 'Nouveau dossier',
            initialValue: '',
            confirmButtonLabel: 'Créer',
            placeholder: 'Nom du dossier'
        });
        if (!folderName) {
            return;
        }
        try {
            const folder = await this.zonesService.create({ name: folderName, is_folder: true });
            if (firstZone) {
                await this.zonesService.addToFolder(folder.id, firstZone.id);
                this.expandedZones.add(folder.id);
            }
            await this.refresh();
            this.widgetEventsService.notifyZoneListChanged();
            this.messages.info(`Dossier "${folderName}" créé`);
        } catch (e) {
            console.error('Zones: create folder error', e);
            this.messages.error(getErrorMessage(e, 'Erreur lors de la création du dossier'));
        }
    }

    /** Range une zone dans un dossier, ou l'en retire. Une zone peut être dans plusieurs dossiers. */
    protected async setZoneInFolder(zone: ZoneDto, folder: ZoneDto, member: boolean): Promise<void> {
        try {
            if (member) {
                await this.zonesService.addToFolder(folder.id, zone.id);
                this.expandedZones.add(folder.id);
            } else {
                await this.zonesService.removeFromFolder(folder.id, zone.id);
            }
            await this.refresh();
            // Le tableau du dossier, s'il est ouvert, change de contenu.
            this.notifyZonesRefreshFromSelf();
            this.widgetEventsService.notifyZoneListChanged();
        } catch (e) {
            console.error('Zones: folder membership error', e);
            this.messages.error(getErrorMessage(e, 'Erreur lors de la mise à jour du dossier'));
        }
    }

    protected buildFolderSubmenu(zone: ZoneDto): ContextMenuItem[] {
        const memberOf = new Set(zone.folder_ids ?? []);
        const items: ContextMenuItem[] = this.getSortedFolders().map(folder => ({
            label: folder.name,
            checked: memberOf.has(folder.id),
            action: () => this.setZoneInFolder(zone, folder, !memberOf.has(folder.id))
        }));
        if (items.length > 0) {
            items.push({ separator: true });
        }
        items.push({
            label: 'Nouveau dossier...',
            iconClass: 'codicon codicon-new-folder',
            action: () => this.createFolder(undefined, zone)
        });
        return items;
    }

    protected buildFolderZonesSubmenu(folder: ZoneDto): ContextMenuItem[] {
        const members = new Set(folder.zone_ids ?? []);
        return this.getSortedPlainZones().map(zone => ({
            label: zone.name,
            checked: members.has(zone.id),
            action: () => this.setZoneInFolder(zone, folder, !members.has(zone.id))
        }));
    }

    protected showFolderContextMenu(folder: ZoneDto, event: React.MouseEvent): void {
        event.preventDefault();
        event.stopPropagation();

        const zonesSubmenu = this.buildFolderZonesSubmenu(folder);
        const items: ContextMenuItem[] = [
            {
                label: 'Ouvrir',
                iconClass: 'codicon codicon-folder-opened',
                action: () => this.openZoneTable(folder)
            },
            {
                label: 'Renommer',
                iconClass: 'codicon codicon-pencil',
                action: () => this.renameZone(folder)
            },
            {
                separator: true
            },
            {
                label: 'Zones du dossier',
                iconClass: 'codicon codicon-list-tree',
                submenu: zonesSubmenu,
                disabled: zonesSubmenu.length === 0
            },
            {
                separator: true
            },
            {
                label: 'Supprimer le dossier',
                iconClass: 'codicon codicon-trash',
                danger: true,
                action: () => this.deleteZone(folder)
            }
        ];

        this.contextMenu = { items, x: event.clientX, y: event.clientY };
        this.update();
    }

    protected async moveGeocache(geocache: GeocacheDto, sourceZoneId: number, targetZoneId: number): Promise<void> {
        try {
            await this.geocachesService.move(geocache.id, targetZoneId);
            // Seules la zone source et la zone cible changent.
            await this.refreshExpandedZones([sourceZoneId, targetZoneId]);
            // Notifier les onglets de zone ouverts (source et cible)
            this.notifyZonesRefreshFromSelf();
            this.messages.info(`Géocache ${geocache.gc_code} déplacée`);
        } catch (e) {
            console.error('Move geocache error', e);
            this.messages.error(getErrorMessage(e, 'Erreur lors du déplacement'));
        }
    }

    protected async copyGeocache(geocache: GeocacheDto, targetZoneId: number): Promise<void> {
        try {
            await this.geocachesService.copy(geocache.id, targetZoneId);
            // Seule la zone cible gagne une géocache (la source est inchangée).
            await this.refreshExpandedZones([targetZoneId]);
            // Notifier les onglets de zone ouverts (cible)
            this.notifyZonesRefreshFromSelf();
            this.messages.info(`Géocache ${geocache.gc_code} copiée vers la zone cible`);
        } catch (e) {
            console.error('Copy geocache error', e);
            this.messages.error(getErrorMessage(e, 'Erreur lors de la copie'));
        }
    }

    // ---- Glisser-déposer d'une géocache vers une autre zone ----

    protected onGeocacheDragStart(geocache: GeocacheDto, sourceZoneId: number, event: React.DragEvent): void {
        this.draggingGeocache = { geocache, sourceZoneId };
        event.dataTransfer.effectAllowed = 'move';
        // Le type MIME custom permet de valider le dragover (types y est lisible,
        // getData ne l'est pas). La charge utile sert de repli au drop.
        event.dataTransfer.setData(GEOCACHE_DND_MIME, JSON.stringify({ geocacheId: geocache.id, sourceZoneId }));
        event.dataTransfer.setData('text/plain', geocache.gc_code);
    }

    protected onGeocacheDragEnd(): void {
        const hadTarget = this.dropTargetZoneId !== undefined;
        this.draggingGeocache = null;
        this.dropTargetZoneId = undefined;
        if (hadTarget) {
            this.update();
        }
    }

    /** Vrai si l'évènement transporte un glisser-déposer de géocache interne. */
    protected isGeocacheDrag(event: React.DragEvent): boolean {
        return this.draggingGeocache !== null
            || Array.from(event.dataTransfer.types).includes(GEOCACHE_DND_MIME);
    }

    protected onZoneDragOver(zone: ZoneDto, event: React.DragEvent): void {
        if (!this.isGeocacheDrag(event)) {
            return;
        }
        // preventDefault (à chaque dragover) autorise le dépôt sur cette cible.
        event.preventDefault();
        event.stopPropagation();
        event.dataTransfer.dropEffect = 'move';
    }

    protected onZoneDragEnter(zone: ZoneDto, event: React.DragEvent): void {
        if (!this.isGeocacheDrag(event)) {
            return;
        }
        event.preventDefault();
        event.stopPropagation();
        // Ne pas surligner la zone source (dépôt sans effet) — cosmétique seulement.
        if (this.draggingGeocache && this.draggingGeocache.sourceZoneId === zone.id) {
            if (this.dropTargetZoneId !== undefined) {
                this.dropTargetZoneId = undefined;
                this.update();
            }
            return;
        }
        if (this.dropTargetZoneId !== zone.id) {
            this.dropTargetZoneId = zone.id;
            this.update();
        }
    }

    protected resolveDraggedGeocache(event: React.DragEvent): { geocache: GeocacheDto; sourceZoneId: number } | null {
        if (this.draggingGeocache) {
            return this.draggingGeocache;
        }
        try {
            const raw = event.dataTransfer.getData(GEOCACHE_DND_MIME);
            if (!raw) {
                return null;
            }
            const { geocacheId, sourceZoneId } = JSON.parse(raw);
            const geocache = this.zoneGeocaches.get(sourceZoneId)?.find(g => g.id === geocacheId);
            return geocache ? { geocache, sourceZoneId } : null;
        } catch {
            return null;
        }
    }

    protected async onZoneDrop(zone: ZoneDto, event: React.DragEvent): Promise<void> {
        if (!this.isGeocacheDrag(event)) {
            return;
        }
        event.preventDefault();
        event.stopPropagation();
        const dragged = this.resolveDraggedGeocache(event);
        this.draggingGeocache = null;
        this.dropTargetZoneId = undefined;
        if (!dragged || dragged.sourceZoneId === zone.id) {
            this.update();
            return;
        }
        // moveGeocache déclenche déjà le rafraîchissement ciblé + update().
        await this.moveGeocache(dragged.geocache, dragged.sourceZoneId, zone.id);
    }

    protected buildGeocacheSortSubmenu(): ContextMenuItem[] {
        const items: ContextMenuItem[] = GEOCACHE_SORT_OPTIONS.map(option => ({
            label: option.label,
            checked: this.geocacheSort.key === option.key,
            action: () => this.setGeocacheSort({ key: option.key })
        }));
        items.push({ separator: true });
        items.push({
            label: 'Croissant',
            checked: this.geocacheSort.direction === 'asc',
            action: () => this.setGeocacheSort({ direction: 'asc' })
        });
        items.push({
            label: 'Décroissant',
            checked: this.geocacheSort.direction === 'desc',
            action: () => this.setGeocacheSort({ direction: 'desc' })
        });
        return items;
    }

    protected showZoneContextMenu(zone: ZoneDto, event: React.MouseEvent, parentFolder?: ZoneDto): void {
        if (zone.is_folder) {
            this.showFolderContextMenu(zone, event);
            return;
        }
        event.preventDefault();
        event.stopPropagation();

        const plainZoneCount = this.zones.filter(z => !z.is_folder).length;
        const folderItems: ContextMenuItem[] = [
            {
                label: 'Ranger dans un dossier',
                iconClass: 'codicon codicon-folder-library',
                submenu: this.buildFolderSubmenu(zone)
            }
        ];
        if (parentFolder) {
            folderItems.push({
                label: `Retirer de "${parentFolder.name}"`,
                iconClass: 'codicon codicon-close',
                action: () => this.setZoneInFolder(zone, parentFolder, false)
            });
        }

        const items: ContextMenuItem[] = [
            {
                label: 'Ouvrir',
                iconClass: 'codicon codicon-folder-opened',
                action: () => this.openZoneTable(zone)
            },
            {
                label: 'Renommer',
                iconClass: 'codicon codicon-pencil',
                action: () => this.renameZone(zone)
            },
            {
                label: 'Dupliquer',
                iconClass: 'codicon codicon-files',
                action: () => this.duplicateZone(zone)
            },
            {
                label: 'Fusionner vers...',
                iconClass: 'codicon codicon-git-merge',
                action: () => {
                    this.mergeDialog = { zone };
                    this.update();
                },
                disabled: plainZoneCount <= 1
            },
            {
                separator: true
            },
            ...folderItems,
            {
                separator: true
            },
            {
                label: 'Trier les caches par',
                iconClass: 'codicon codicon-arrow-swap',
                submenu: this.buildGeocacheSortSubmenu()
            },
            {
                separator: true
            },
            {
                label: 'Supprimer',
                iconClass: 'codicon codicon-trash',
                danger: true,
                action: () => this.deleteZone(zone)
            }
        ];

        this.contextMenu = {
            items,
            x: event.clientX,
            y: event.clientY
        };
        this.update();
    }

    protected showGeocacheContextMenu(geocache: GeocacheDto, zoneId: number, event: React.MouseEvent): void {
        event.preventDefault();
        event.stopPropagation();

        const items: ContextMenuItem[] = [
            {
                label: 'Ouvrir',
                iconClass: 'codicon codicon-book',
                action: () => this.openGeocacheDetails(geocache)
            },
            {
                label: 'Déplacer vers...',
                iconClass: 'codicon codicon-move',
                action: () => {
                    this.moveDialog = { geocache, zoneId };
                    this.update();
                },
                disabled: this.zones.filter(z => !z.is_folder).length <= 1
            },
            {
                label: 'Copier vers...',
                iconClass: 'codicon codicon-copy',
                action: () => {
                    this.copyDialog = { geocache, zoneId };
                    this.update();
                },
                disabled: this.zones.filter(z => !z.is_folder).length <= 1
            },
            {
                separator: true
            },
            {
                label: 'Supprimer',
                iconClass: 'codicon codicon-trash',
                danger: true,
                action: async () => {
                    const dialog = new ConfirmDialog({
                        title: 'Supprimer la géocache',
                        msg: `Voulez-vous vraiment supprimer ${geocache.gc_code} ?`,
                        ok: Dialog.OK,
                        cancel: Dialog.CANCEL
                    });
                    
                    const confirmed = await dialog.open();
                    if (!confirmed) {
                        return;
                    }

                    try {
                        await this.geocachesService.delete(geocache.id);

                        // Seule la zone de la géocache supprimée doit être rechargée.
                        await this.refreshExpandedZones([zoneId]);
                        // Notifier un éventuel onglet de zone ouvert sur cette zone
                        this.notifyZonesRefreshFromSelf();

                        this.messages.info(`Géocache ${geocache.gc_code} supprimée`);
                    } catch (e) {
                        console.error('Delete geocache error', e);
                        this.messages.error(getErrorMessage(e, 'Erreur lors de la suppression'));
                    }
                }
            }
        ];

        this.contextMenu = {
            items,
            x: event.clientX,
            y: event.clientY
        };
        this.update();
    }

    protected closeContextMenu(): void {
        this.contextMenu = null;
        this.update();
    }

    protected closeMoveDialog(): void {
        this.moveDialog = null;
        this.update();
    }

    protected closeCopyDialog(): void {
        this.copyDialog = null;
        this.update();
    }

    protected closeMergeDialog(): void {
        this.mergeDialog = null;
        this.update();
    }

    protected toggleZoneForm(): void {
        this.zoneFormExpanded = !this.zoneFormExpanded;
        this.update();
    }

    protected async onAddZoneSubmit(event: React.FormEvent<HTMLFormElement>): Promise<void> {
        event.preventDefault();
        const form = event.currentTarget;
        const formData = new FormData(form);
        const name = (formData.get('name') as string || '').trim();
        const description = (formData.get('description') as string || '').trim();
        if (!name) { return; }

        try {
            await this.zonesService.create({ name, description });
            form.reset();
            this.zoneFormExpanded = false;
            this.addFormVisible = false;
            this.zoneFilter = '';
            this.activeItemId = undefined;
            await this.refresh();
            this.widgetEventsService.notifyZoneListChanged();
            this.messages.info(`Zone "${name}" créée`);
        } catch (e) {
            console.error('Zones: create error', e);
            this.messages.error('Erreur lors de la création de la zone');
        }
    }

    // Méthode supprimée - on utilise maintenant le composant GeocacheIcon directement

    /**
     * Émet requestZonesRefresh pour notifier les autres widgets (onglets de zone
     * ouverts) tout en évitant que CE widget ne se rafraîchisse une 2e fois via
     * son propre handler — il vient déjà de se mettre à jour localement.
     */
    protected notifyZonesRefreshFromSelf(): void {
        this.selfTriggeringZonesRefresh = true;
        try {
            this.widgetEventsService.requestZonesRefresh();
        } finally {
            this.selfTriggeringZonesRefresh = false;
        }
    }

    /**
     * Rafraîchit la liste des zones (compteurs, zone active) puis recharge les
     * géocaches des zones dépliées.
     *
     * @param zoneIds Si fourni, invalidation **ciblée**: seules ces zones (si
     * dépliées) sont rechargées; les autres zones dépliées conservent leurs
     * données déjà en cache. Sinon rafraîchissement global: les zones repliées
     * voient leur cache purgé (rechargé à la prochaine ouverture) et toutes les
     * zones dépliées sont rechargées.
     *
     * Dans les deux cas les rechargements s'exécutent en parallèle.
     */
    protected async refreshExpandedZones(zoneIds?: number[]): Promise<void> {
        if (zoneIds !== undefined) {
            const targetIds = zoneIds.filter(id => this.expandedZones.has(id));
            await this.refresh();
            await Promise.all(targetIds.map(id => this.loadGeocachesForZone(id, { force: true })));
            return;
        }

        // Rafraîchissement global: purge du cache des zones repliées pour éviter
        // de servir des données périmées à la prochaine ouverture.
        for (const cachedId of Array.from(this.zoneGeocaches.keys())) {
            if (!this.expandedZones.has(cachedId)) {
                this.zoneGeocaches.delete(cachedId);
            }
        }

        await this.refresh();
        await Promise.all(
            Array.from(this.expandedZones).map(id => this.loadGeocachesForZone(id, { force: true }))
        );
    }

    /**
     * Debounce de `refreshExpandedZones` pour les événements `onDidChangeGeocache` :
     * les actions en lot (envoi de plusieurs logs…) émettent un événement par
     * géocache, un seul rechargement suffit une fois la rafale terminée.
     */
    private scheduleRefreshExpandedZones(): void {
        if (this.refreshExpandedZonesDebounceTimer !== undefined) {
            window.clearTimeout(this.refreshExpandedZonesDebounceTimer);
        }
        this.refreshExpandedZonesDebounceTimer = window.setTimeout(() => {
            this.refreshExpandedZonesDebounceTimer = undefined;
            void this.refreshExpandedZones();
        }, 300);
    }

    protected renderSortControls(): React.ReactNode {
        return (
            <div className='zone-sort-controls'>
                <select
                    className='zone-sort-select geo-ui-field'
                    value={this.zoneSort.key}
                    onChange={event => this.setZoneSort({ key: event.currentTarget.value as ZoneSortKey })}
                    title='Critère de tri'
                    aria-label='Critère de tri des zones'
                >
                    {ZONE_SORT_OPTIONS.map(option => (
                        <option key={option.key} value={option.key}>{option.label}</option>
                    ))}
                </select>
                <IconButton
                    icon={this.zoneSort.direction === 'asc' ? 'codicon-arrow-up' : 'codicon-arrow-down'}
                    label={this.zoneSort.direction === 'asc' ? 'Tri croissant' : 'Tri décroissant'}
                    onClick={() => this.toggleZoneSortDirection()}
                />
            </div>
        );
    }

    // ---- Navigation clavier / accessibilité de l'arbre (pattern WAI-ARIA tree) ----

    /**
     * Une zone rangée dans plusieurs dossiers apparaît plusieurs fois : son
     * identifiant d'élément porte donc le dossier sous lequel elle est affichée.
     */
    protected zoneItemId(zoneId: number, parentFolderId?: number): string {
        return parentFolderId === undefined ? `z-${zoneId}` : `z-${parentFolderId}-${zoneId}`;
    }

    protected geocacheItemId(zoneId: number, geocacheId: number, parentFolderId?: number): string {
        return parentFolderId === undefined
            ? `g-${zoneId}-${geocacheId}`
            : `g-${parentFolderId}-${zoneId}-${geocacheId}`;
    }

    protected itemDomId(itemId: string): string {
        return `zones-tree-item-${itemId}`;
    }

    /** Liste à plat des éléments visibles de l'arbre, dans l'ordre d'affichage. */
    protected getVisibleItems(): TreeItem[] {
        const items: TreeItem[] = [];
        const pushZone = (zone: ZoneDto, parentFolder?: ZoneDto): void => {
            const itemId = this.zoneItemId(zone.id, parentFolder?.id);
            items.push({
                itemId,
                kind: 'zone',
                zone,
                parentItemId: parentFolder ? this.zoneItemId(parentFolder.id) : undefined,
            });
            if (!this.expandedZones.has(zone.id) || this.loadingZones.has(zone.id)) {
                return;
            }
            const geocaches = this.zoneGeocaches.get(zone.id);
            for (const gc of geocaches && geocaches.length > 0 ? this.getSortedGeocaches(geocaches) : []) {
                items.push({
                    itemId: this.geocacheItemId(zone.id, gc.id, parentFolder?.id),
                    kind: 'geocache',
                    zone,
                    geocache: gc,
                    parentItemId: itemId,
                });
            }
        };
        for (const zone of this.visibleRoots()) {
            if (!zone.is_folder) {
                pushZone(zone);
                continue;
            }
            items.push({ itemId: this.zoneItemId(zone.id), kind: 'folder', zone });
            if (this.expandedZones.has(zone.id)) {
                this.getFolderZones(zone).forEach(member => pushZone(member, zone));
            }
        }
        return items;
    }

    protected setActiveItem(itemId: string | undefined, options: { scroll?: boolean } = {}): void {
        if (this.activeItemId === itemId) {
            return;
        }
        this.activeItemId = itemId;
        this.update();
        if (itemId && options.scroll !== false) {
            const domId = this.itemDomId(itemId);
            window.requestAnimationFrame(() => {
                document.getElementById(domId)?.scrollIntoView({ block: 'nearest' });
            });
        }
    }

    protected onTreeFocus(): void {
        this.treeFocused = true;
        if (!this.activeItemId) {
            const items = this.getVisibleItems();
            if (items.length > 0) {
                const activeZoneItem = this.activeZoneId !== undefined
                    ? items.find(item => item.kind !== 'geocache' && item.zone.id === this.activeZoneId)
                    : undefined;
                this.activeItemId = (activeZoneItem ?? items[0]).itemId;
            }
        }
        this.update();
    }

    protected onTreeBlur(): void {
        this.treeFocused = false;
        this.update();
    }

    protected onTreeKeyDown(event: React.KeyboardEvent<HTMLDivElement>): void {
        const items = this.getVisibleItems();
        if (items.length === 0) {
            return;
        }
        const currentIndex = items.findIndex(item => item.itemId === this.activeItemId);
        const current = currentIndex >= 0 ? items[currentIndex] : undefined;

        switch (event.key) {
            case 'ArrowDown': {
                event.preventDefault();
                const next = currentIndex < 0 ? 0 : Math.min(currentIndex + 1, items.length - 1);
                this.setActiveItem(items[next].itemId);
                break;
            }
            case 'ArrowUp': {
                event.preventDefault();
                const prev = currentIndex < 0 ? 0 : Math.max(currentIndex - 1, 0);
                this.setActiveItem(items[prev].itemId);
                break;
            }
            case 'Home': {
                event.preventDefault();
                this.setActiveItem(items[0].itemId);
                break;
            }
            case 'End': {
                event.preventDefault();
                this.setActiveItem(items[items.length - 1].itemId);
                break;
            }
            case 'ArrowRight': {
                event.preventDefault();
                if (!current) {
                    this.setActiveItem(items[0].itemId);
                    break;
                }
                if (current.kind !== 'geocache' && this.hasChildren(current.zone)) {
                    if (!this.expandedZones.has(current.zone.id)) {
                        void this.toggleZone(current.zone.id);
                    } else {
                        const child = items[currentIndex + 1];
                        if (child && child.parentItemId === current.itemId) {
                            this.setActiveItem(child.itemId);
                        }
                    }
                }
                break;
            }
            case 'ArrowLeft': {
                event.preventDefault();
                if (!current) {
                    this.setActiveItem(items[0].itemId);
                    break;
                }
                if (current.kind !== 'geocache' && this.expandedZones.has(current.zone.id)) {
                    void this.toggleZone(current.zone.id);
                } else if (current.parentItemId) {
                    this.setActiveItem(current.parentItemId);
                }
                break;
            }
            case 'Enter':
            case ' ': {
                event.preventDefault();
                if (!current) {
                    break;
                }
                if (current.kind !== 'geocache') {
                    void this.openZoneTable(current.zone);
                } else if (current.geocache) {
                    void this.openGeocacheDetails(current.geocache);
                }
                break;
            }
            default:
                break;
        }
    }

    protected render(): React.ReactNode {
        // Les dialogues de déplacement, de copie et de fusion visent une vraie zone.
        const sortedZones = this.getSortedPlainZones();

        const roots = this.visibleRoots();
        const showAddForm = this.addFormVisible;
        const zoneCount = this.zones.filter(zone => !zone.is_folder).length;
        const filtering = this.zoneFilter.trim().length > 0;

        return (
            <div style={{ display: 'flex', flexDirection: 'column', height: '100%', padding: '8px', boxSizing: 'border-box' }}>
                {/* Ligne 1 : filtre + actions */}
                <div className='zones-tree-toolbar-row'>
                    <SearchInput
                        ref={this.searchInputRef}
                        label='Filtrer les zones et dossiers'
                        placeholder='Filtrer les zones…'
                        value={this.zoneFilter}
                        onChange={event => this.setZoneFilter(event.target.value)}
                        onKeyDown={event => {
                            if (event.key === 'Escape' && this.zoneFilter) {
                                event.preventDefault();
                                this.setZoneFilter('');
                            } else if (event.key === 'ArrowDown') {
                                event.preventDefault();
                                this.treeNodeRef.current?.focus();
                            }
                        }}
                    />
                    {filtering && (
                        <IconButton
                            icon='codicon-clear-all'
                            label='Effacer le filtre'
                            onClick={() => { this.setZoneFilter(''); this.searchInputRef.current?.focus(); }}
                        />
                    )}
                    <IconButton
                        icon='codicon-add'
                        label='Nouvelle zone'
                        aria-expanded={showAddForm}
                        onClick={() => { this.addFormVisible = !this.addFormVisible; this.update(); }}
                    />
                    <IconButton
                        icon='codicon-new-folder'
                        label='Créer un dossier (regroupe plusieurs zones)'
                        onClick={e => this.onAddFolderClick(e)}
                    />
                    <IconButton
                        icon='codicon-refresh'
                        label='Recharger les zones'
                        onClick={() => void this.refresh()}
                    />
                </div>

                {/* Ligne 2 : tri + compteur + repli */}
                <div className='zones-tree-toolbar-row zones-tree-toolbar-row--sort'>
                    {this.renderSortControls()}
                    <span className='zones-tree-count'>{zoneCount} zone{zoneCount > 1 ? 's' : ''}</span>
                    <IconButton
                        icon='codicon-collapse-all'
                        label='Tout replier'
                        onClick={() => { this.expandedZones.clear(); this.activeItemId = undefined; this.update(); }}
                    />
                </div>

                {/* Formulaire d'ajout de zone (compact: une ligne, description repliable) */}
                {showAddForm && (
                <form
                    className='zone-add-form'
                    onSubmit={e => this.onAddZoneSubmit(e)}
                    onKeyDown={e => {
                        if (e.key === 'Escape') {
                            e.preventDefault();
                            this.addFormVisible = false;
                            this.update();
                            this.searchInputRef.current?.focus();
                        }
                    }}
                >
                    <div className='zone-add-row'>
                        <input
                            autoFocus
                            className='zone-add-input'
                            name='name'
                            placeholder='Nouvelle zone'
                            aria-label='Nom de la nouvelle zone'
                        />
                        <button
                            type='button'
                            className='zone-add-toggle'
                            onClick={() => this.toggleZoneForm()}
                            aria-expanded={this.zoneFormExpanded}
                            aria-label='Ajouter une description'
                            title={this.zoneFormExpanded ? 'Masquer la description' : 'Ajouter une description'}
                        >
                            {this.zoneFormExpanded ? '▴' : '▾'}
                        </button>
                        <button
                            type='submit'
                            className='theia-button zone-add-submit'
                            aria-label='Ajouter la zone'
                            title='Ajouter la zone'
                        >
                            ＋
                        </button>
                    </div>
                    {this.zoneFormExpanded && (
                        <input
                            className='zone-add-input'
                            name='description'
                            placeholder='Description (optionnel)'
                            aria-label='Description de la zone'
                        />
                    )}
                </form>
                )}

                {/* Arbre de navigation */}
                <div style={{ flex: 1, minHeight: 0, overflow: 'auto' }}>
                    {this.treeStatus === 'loading' && this.zones.length === 0 ? (
                        <LoadingState compact message='Chargement des zones…' />
                    ) : this.treeStatus === 'error' && this.zones.length === 0 ? (
                        <ErrorState
                            compact
                            title='Zones indisponibles'
                            message='Vérifiez la connexion au serveur.'
                            onRetry={() => void this.refresh()}
                        />
                    ) : this.zones.length === 0 ? (
                        <EmptyState
                            icon='fa-map-signs'
                            title='Aucune zone'
                            description='Créez une zone pour commencer.'
                            action={<Button variant='secondary' onClick={() => { this.addFormVisible = true; this.update(); }}>Créer une zone</Button>}
                        />
                    ) : roots.length === 0 ? (
                        <EmptyState
                            icon='fa-search'
                            title='Aucun résultat'
                            description={`Aucune zone ne correspond à « ${this.zoneFilter.trim()} ».`}
                            action={<Button variant='secondary' onClick={() => this.setZoneFilter('')}>Réinitialiser le filtre</Button>}
                        />
                    ) : (
                        <div
                            ref={this.treeNodeRef}
                            role='tree'
                            aria-label='Zones et géocaches'
                            tabIndex={0}
                            aria-activedescendant={this.activeItemId ? this.itemDomId(this.activeItemId) : undefined}
                            onKeyDown={e => this.onTreeKeyDown(e)}
                            onFocus={() => this.onTreeFocus()}
                            onBlur={() => this.onTreeBlur()}
                            style={{ outline: 'none' }}
                        >
                            {roots.map(zone => zone.is_folder
                                ? this.renderFolderNode(zone)
                                : this.renderZoneNode(zone))}
                        </div>
                    )}
                </div>

                {/* Menu contextuel */}
                {this.contextMenu && (
                    <ContextMenu
                        items={this.contextMenu.items}
                        x={this.contextMenu.x}
                        y={this.contextMenu.y}
                        onClose={() => this.closeContextMenu()}
                    />
                )}

                {/* Dialog de déplacement */}
                {this.moveDialog && (
                    <MoveGeocacheDialog
                        geocacheName={`${this.moveDialog.geocache.gc_code} - ${this.moveDialog.geocache.name}`}
                        currentZoneId={this.moveDialog.zoneId}
                        zones={sortedZones}
                        onMove={async (targetZoneId) => {
                            await this.moveGeocache(this.moveDialog!.geocache, this.moveDialog!.zoneId, targetZoneId);
                            this.closeMoveDialog();
                        }}
                        onCancel={() => this.closeMoveDialog()}
                    />
                )}

                {/* Dialog de copie */}
                {this.copyDialog && (
                    <MoveGeocacheDialog
                        geocacheName={`${this.copyDialog.geocache.gc_code} - ${this.copyDialog.geocache.name}`}
                        currentZoneId={this.copyDialog.zoneId}
                        zones={sortedZones}
                        onMove={async (targetZoneId) => {
                            await this.copyGeocache(this.copyDialog!.geocache, targetZoneId);
                            this.closeCopyDialog();
                        }}
                        onCancel={() => this.closeCopyDialog()}
                        title="Copier vers une zone"
                        actionLabel="Copier"
                    />
                )}

                {/* Dialog de fusion de zone */}
                {this.mergeDialog && (
                    <MoveGeocacheDialog
                        geocacheName={`la zone "${this.mergeDialog.zone.name}"`}
                        currentZoneId={this.mergeDialog.zone.id}
                        zones={sortedZones}
                        onMove={async (targetZoneId) => {
                            const sourceZone = this.mergeDialog!.zone;
                            this.closeMergeDialog();
                            await this.mergeZone(sourceZone, targetZoneId);
                        }}
                        onCancel={() => this.closeMergeDialog()}
                        title="Fusionner vers une zone"
                        actionLabel="Fusionner"
                    />
                )}
            </div>
        );
    }

    /** Bouton « dossier » du formulaire : reprend le nom saisi, sinon le demande. */
    protected onAddFolderClick(event: React.MouseEvent<HTMLButtonElement>): void {
        const form = event.currentTarget.form;
        const input = form?.elements.namedItem('name') as HTMLInputElement | null;
        const name = (input?.value || '').trim();
        void this.createFolder(name || undefined).then(() => form?.reset());
    }

    protected renderFolderNode(folder: ZoneDto): React.ReactNode {
        const isExpanded = this.expandedZones.has(folder.id);
        const isActive = this.activeZoneId === folder.id;
        const members = this.getFolderZones(folder);
        const hasChildren = members.length > 0;
        const itemId = this.zoneItemId(folder.id);
        const isFocused = this.treeFocused && this.activeItemId === itemId;
        const count = folder.geocaches_count ?? 0;
        const summary = `${members.length} zone${members.length > 1 ? 's' : ''}, ${count} géocache${count > 1 ? 's' : ''}`;

        return (
            <div key={`folder-${folder.id}`} style={{ marginBottom: 4 }} role='none'>
                <div
                    id={this.itemDomId(itemId)}
                    role='treeitem'
                    aria-level={1}
                    aria-selected={isFocused}
                    aria-expanded={hasChildren ? isExpanded : undefined}
                    aria-label={`Dossier ${folder.name}, ${summary}`}
                    className={`zone-node zone-node--folder${isActive ? ' zone-node--active' : ''}${isFocused ? ' zone-node--focused' : ''}`}
                    title={`Dossier ${folder.name} — ${summary}\n(Double-cliquer pour ouvrir le tableau de toutes ses zones)`}
                    onMouseDown={() => this.setActiveItem(itemId, { scroll: false })}
                    onClick={() => this.onZoneRowClick(folder)}
                    onDoubleClick={() => this.onZoneRowDoubleClick(folder)}
                    onContextMenu={(e) => this.showFolderContextMenu(folder, e)}
                >
                    <span style={{ width: 16, display: 'inline-block', userSelect: 'none' }}>
                        {hasChildren && (
                            <span className={isExpanded ? 'codicon codicon-chevron-down' : 'codicon codicon-chevron-right'} aria-hidden='true' />
                        )}
                    </span>
                    <span className='codicon codicon-folder-library' aria-hidden='true' style={{ marginRight: 6 }} />
                    <span className='zone-name'>{folder.name}</span>
                    <span className='zone-row-badge'><Badge>{count}</Badge></span>
                    <button
                        type='button'
                        className='zone-open-table'
                        tabIndex={-1}
                        title={`Ouvrir le tableau : ${folder.name}`}
                        aria-label={`Ouvrir le tableau : ${folder.name}`}
                        onMouseDown={e => e.stopPropagation()}
                        onClick={e => { e.stopPropagation(); this.onZoneRowDoubleClick(folder); }}
                        onDoubleClick={e => e.stopPropagation()}
                    >
                        <span className='codicon codicon-table' aria-hidden='true' />
                    </button>
                </div>

                {isExpanded && (
                    <div role='group' style={{ marginLeft: 16, marginTop: 2 }}>
                        {members.length === 0 ? (
                            <div style={{ padding: '4px 6px', fontSize: '0.85em', opacity: 0.6 }}>
                                Dossier vide — clic droit sur une zone : « Ranger dans un dossier »
                            </div>
                        ) : (
                            members.map(zone => this.renderZoneNode(zone, folder))
                        )}
                    </div>
                )}
            </div>
        );
    }

    protected renderZoneNode(zone: ZoneDto, parentFolder?: ZoneDto): React.ReactNode {
        const isExpanded = this.expandedZones.has(zone.id);
        const isActive = this.activeZoneId === zone.id;
        const isLoading = this.loadingZones.has(zone.id);
        const geocaches = this.zoneGeocaches.get(zone.id) || [];
        const hasChildren = zone.geocaches_count > 0;
        const itemId = this.zoneItemId(zone.id, parentFolder?.id);
        const isFocused = this.treeFocused && this.activeItemId === itemId;
        const isDropTarget = this.dropTargetZoneId === zone.id;
        const level = parentFolder ? 2 : 1;

        return (
            <div
                key={zone.id}
                style={{ marginBottom: 4 }}
                role='none'
                onDragOver={(e) => this.onZoneDragOver(zone, e)}
                onDragEnter={(e) => this.onZoneDragEnter(zone, e)}
                onDrop={(e) => this.onZoneDrop(zone, e)}
            >
                {/* Ligne de la zone */}
                <div
                    id={this.itemDomId(itemId)}
                    role='treeitem'
                    aria-level={level}
                    aria-selected={isFocused}
                    aria-expanded={hasChildren ? isExpanded : undefined}
                    aria-label={`Zone ${zone.name}, ${zone.geocaches_count} géocache${zone.geocaches_count > 1 ? 's' : ''}`}
                    className={`zone-node${isActive ? ' zone-node--active' : ''}${isFocused ? ' zone-node--focused' : ''}${isDropTarget ? ' zone-node--drop-target' : ''}`}
                    title={zone.description ? `${zone.name}\n${zone.description}\n(Double-cliquer pour ouvrir le tableau)` : `${zone.name}\n(Double-cliquer pour ouvrir le tableau)`}
                    onMouseDown={() => this.setActiveItem(itemId, { scroll: false })}
                    onClick={() => this.onZoneRowClick(zone)}
                    onDoubleClick={() => this.onZoneRowDoubleClick(zone)}
                    onContextMenu={(e) => this.showZoneContextMenu(zone, e, parentFolder)}
                >
                    {/* Icône expand/collapse (purement visuelle: tout le clic ligne déplie) */}
                    <span
                        style={{
                            width: 16,
                            display: 'inline-block',
                            userSelect: 'none',
                        }}
                    >
                        {zone.geocaches_count > 0 && (
                            <span className={isExpanded ? 'codicon codicon-chevron-down' : 'codicon codicon-chevron-right'} aria-hidden='true' />
                        )}
                    </span>

                    {/* Icône de zone */}
                    <span className='codicon codicon-layers' aria-hidden='true' style={{ marginRight: 6 }} />

                    {/* Nom de la zone */}
                    <span className='zone-name'>{zone.name}</span>

                    <span className='zone-row-badge'><Badge>{zone.geocaches_count}</Badge></span>
                    <button
                        type='button'
                        className='zone-open-table'
                        tabIndex={-1}
                        title={`Ouvrir le tableau : ${zone.name}`}
                        aria-label={`Ouvrir le tableau : ${zone.name}`}
                        onMouseDown={e => e.stopPropagation()}
                        onClick={e => { e.stopPropagation(); this.onZoneRowDoubleClick(zone); }}
                        onDoubleClick={e => e.stopPropagation()}
                    >
                        <span className='codicon codicon-table' aria-hidden='true' />
                    </button>
                </div>

                {/* Géocaches (si la zone est dépliée) */}
                {isExpanded && (
                    <div role='group' style={{ marginLeft: 20, marginTop: 2 }}>
                        {isLoading ? (
                            <div style={{ padding: '4px 6px', fontSize: '0.85em', opacity: 0.6 }}>
                                Chargement...
                            </div>
                        ) : geocaches.length === 0 ? (
                            <div style={{ padding: '4px 6px', fontSize: '0.85em', opacity: 0.6 }}>
                                Aucune géocache
                            </div>
                        ) : (
                            this.getSortedGeocaches(geocaches).map(gc => this.renderGeocacheNode(gc, zone.id, parentFolder?.id))
                        )}
                    </div>
                )}
            </div>
        );
    }

    protected renderGeocacheNode(geocache: GeocacheDto, zoneId: number, parentFolderId?: number): React.ReactNode {
        const itemId = this.geocacheItemId(zoneId, geocache.id, parentFolderId);
        const isFocused = this.treeFocused && this.activeItemId === itemId;
        return (
            <GeocacheNode
                key={geocache.id}
                geocache={geocache}
                zoneId={zoneId}
                itemId={itemId}
                domId={this.itemDomId(itemId)}
                level={parentFolderId === undefined ? 2 : 3}
                isFocused={isFocused}
                onOpen={this.handleGeocacheOpen}
                onContextMenu={this.handleGeocacheContextMenu}
                onDragStart={this.handleGeocacheDragStartBound}
                onDragEnd={this.handleGeocacheDragEndBound}
            />
        );
    }
}

