import * as React from 'react';
import type { SortingState } from '@tanstack/react-table';
import { GeocachesTable, Geocache, GeocachesTableColumnId } from './geocaches-table';
import type { DistanceOrigin } from './geocache-distance-origin-store';
import { OutingPlanCacheFlags } from './outing-plan-types';
import type { FriendAnalysisSummary } from './friend-outing-state';
import { ImportGpxDialog } from './import-gpx-dialog';
import { ImportBookmarkListDialog } from './import-bookmark-list-dialog';
import { ImportPocketQueryDialog } from './import-pocket-query-dialog';
import { MoveGeocacheDialog } from './move-geocache-dialog';
import { ImportAroundDialog, ImportAroundCenter, ImportAroundRequest } from './import-around-dialog';
import { ImportProgressCallback } from './import-dialog-shell';
import { EmptyState, LoadingState } from './state-views';
import { FriendOutingSidePanel } from './friend-outing-side-panel';
import type { FriendFilter, FriendOuting } from './friend-outing-state';
import type { FriendGroup } from './friend-groups-state';
import type { FriendFindsProgress, FriendZoneScanEntry, GeocachingFriend } from './friends-types';
import type { MapOpening } from './map/map-auto-open';
import { useAnchoredPopover } from './map/map-explorer-tools';

type SelectionDialogState = { geocacheIds: number[] } | null;

const MAP_OPENING_CHOICES: Array<{ value: MapOpening; label: string; description: string }> = [
    { value: 'automatic', label: 'Zones et fiches', description: 'La carte de zone s\u2019ouvre au chargement, une carte dédiée s\u2019ouvre avec chaque fiche.' },
    { value: 'zone', label: 'Zones uniquement', description: 'Seule la carte de zone s\u2019ouvre automatiquement ; les fiches n\u2019ouvrent pas de carte.' },
    { value: 'manual', label: 'À la demande', description: 'Aucune carte ne s\u2019ouvre seule ; le bouton « Carte » l\u2019ouvre ou la réaffiche.' }
];

/**
 * Bouton « Carte » de l'en-tête de zone : ouverture explicite (révèle ou crée la
 * carte) + choix du mode d'ouverture automatique via un petit popover local.
 */
const ZoneMapControls: React.FC<{
    mapOpening: MapOpening;
    onMapOpeningChange: (mode: MapOpening) => void;
    onOpenZoneMap: () => void;
}> = ({ mapOpening, onMapOpeningChange, onOpenZoneMap }) => {
    const panelRef = React.useRef<HTMLDivElement>(null);
    const buttonRef = React.useRef<HTMLButtonElement>(null);
    const panelId = React.useId();
    useAnchoredPopover(panelRef, buttonRef, `[data-map-opening="${mapOpening}"]`);

    return (
        <span className='geoapp-zone-map-controls'>
            <button
                type='button'
                className='geo-ui-button geo-ui-button--ghost geoapp-zone-map-controls__open'
                onClick={onOpenZoneMap}
                title='Ouvrir ou réafficher la carte de la zone'
                aria-label='Carte de la zone'
            >
                <span className='codicon codicon-map' aria-hidden='true' />
                <span className='geoapp-zone-map-controls__label'>Carte</span>
            </button>
            <button
                type='button'
                ref={buttonRef}
                className='geo-ui-button geo-ui-button--ghost geoapp-zone-map-controls__options'
                popoverTarget={panelId}
                title='Ouverture des cartes (zones et fiches)'
                aria-label='Ouverture des cartes'
            >
                <span className='codicon codicon-chevron-down' aria-hidden='true' />
            </button>
            <div id={panelId} popover='auto' ref={panelRef} className='geoapp-zone-map-opening' role='group' aria-label='Ouverture des cartes'>
                <div className='geoapp-zone-map-opening__title'>Ouverture des cartes</div>
                {MAP_OPENING_CHOICES.map(choice => (
                    <button
                        key={choice.value}
                        type='button'
                        data-map-opening={choice.value}
                        className='geoapp-zone-map-opening__choice'
                        aria-pressed={mapOpening === choice.value}
                        onClick={() => onMapOpeningChange(choice.value)}
                    >
                        <span className='geoapp-zone-map-opening__check' aria-hidden='true'>{mapOpening === choice.value ? '✓' : ''}</span>
                        <span className='geoapp-zone-map-opening__choice-text'>
                            <span className='geoapp-zone-map-opening__choice-label'>{choice.label}</span>
                            <span className='geoapp-zone-map-opening__choice-desc'>{choice.description}</span>
                        </span>
                    </button>
                ))}
                <div className='geoapp-zone-map-opening__scope'>Depuis les tableaux de zones · sur cet appareil</div>
            </div>
        </span>
    );
};

export interface ZoneGeocachesViewProps {
    titleLabel: string;
    zoneId?: number;
    rows: Geocache[];
    zones: Array<{ id: number; name: string }>;
    currentZoneId?: number;
    /** Réglage local d'ouverture automatique des cartes + ouverture explicite. */
    mapOpening?: MapOpening;
    onMapOpeningChange?: (mode: MapOpening) => void;
    onOpenZoneMap?: () => void;
    /** Le tableau montre un dossier : ses zones, cibles possibles des imports. */
    folderZones?: Array<{ id: number; name: string }>;
    /** Zone du dossier qui reçoit les imports. */
    importZoneId?: number;
    onImportZoneChange?: (zoneId: number) => void;
    tableVisibleColumnIds: GeocachesTableColumnId[];
    loading: boolean;
    isImporting: boolean;
    backendUrl: string;
    /** Vrai pendant l'import d'une géocache par code GC : le bouton « Importer » passe en attente. */
    isAddingGeocache: boolean;
    showImportDialog: boolean;
    showBookmarkListDialog: boolean;
    showPocketQueryDialog: boolean;
    copySelectedDialog: SelectionDialogState;
    moveSelectedDialog: SelectionDialogState;
    onSubmitAddGeocache: (event: React.FormEvent<HTMLFormElement>) => void | Promise<void>;
    onOpenImportDialog: () => void;
    onOpenBookmarkListDialog: () => void;
    onOpenPocketQueryDialog: () => void;
    onStartImportAround: () => void;
    onRowClick: (geocache: Geocache) => void | Promise<void>;
    onDeleteSelected: (ids: number[]) => void | Promise<void>;
    onRefreshSelected: (ids: number[]) => void | Promise<void>;
    onLogSelected: (ids: number[]) => void;
    onCopySelected: (ids: number[]) => void | Promise<void>;
    onMoveSelected: (ids: number[]) => void | Promise<void>;
    onApplyPluginSelected: (ids: number[]) => void | Promise<void>;
    onAnalyzeWithAiSelected: (ids: number[]) => void | Promise<void>;
    /** Une analyse IA est en cours : le bouton de la barre d'actions passe en attente. */
    analyzingWithAi?: boolean;
    /** Hors mode sortie : la sélection du tableau ouvre une sortie. */
    onStartOutingWithSelection?: (ids: number[]) => void;
    /** En mode sortie : la sélection du tableau s'ajoute au périmètre. */
    onAddSelectionToOuting?: (ids: number[]) => void;
    onExportGpxSelected: (ids: number[]) => void | Promise<void>;
    /** Un export GPX est en cours : le bouton de la barre d'actions passe en attente. */
    exportingGpx?: boolean;
    onDelete: (geocache: Geocache) => void | Promise<void>;
    /** Lignes en attente de suppression (fenêtre d'undo) : affichées estompées. */
    pendingDeleteIds?: ReadonlySet<number>;
    onRefresh: (id: number) => void | Promise<void>;
    onMove: (geocache: Geocache, targetZoneId: number) => void | Promise<void>;
    onCopy: (geocache: Geocache, targetZoneId: number) => void | Promise<void>;
    onImportAround: (geocache: Geocache) => void | Promise<void>;
    onTableVisibleColumnIdsChange: (columnIds: GeocachesTableColumnId[]) => void;
    /** Tri du tableau, persisté par zone dans le widget. */
    tableSorting: SortingState;
    onTableSortingChange: (sorting: SortingState) => void;
    /** Origine des distances (colonne « Distance », filtre `@distance:`), persistée par zone. */
    distanceOrigin?: DistanceOrigin | null;
    /** La géocache devient l'origine des distances. */
    onSetDistanceOrigin?: (geocache: Geocache) => void;
    /** Retire l'origine des distances. */
    onClearDistanceOrigin?: () => void;
    onFilteredDataChange?: (geocaches: Geocache[]) => void;
    onSelectionChange?: (geocacheIds: number[]) => void;
    selectedGeocacheIds?: number[];
    /** Requête de filtre poussée par l'IA (§26) : chaque `seq` applique `value`. */
    appliedSearchQuery?: { value: string; seq: number };
    onImportGpx: (file: File, updateExisting: boolean, onProgress?: ImportProgressCallback) => Promise<void>;
    onImportBookmarkList: (bookmarkCode: string, updateExisting: boolean, onProgress?: ImportProgressCallback) => Promise<void>;
    onImportPocketQuery: (pqCode: string, updateExisting: boolean, onProgress?: ImportProgressCallback) => Promise<void>;
    onCancelImportDialog: () => void;
    onCancelBookmarkListDialog: () => void;
    onCancelPocketQueryDialog: () => void;
    onCancelImport: () => void;
    onConfirmCopySelected: (targetZoneId: number) => void | Promise<void>;
    onCancelCopySelected: () => void;
    onConfirmMoveSelected: (targetZoneId: number) => void | Promise<void>;
    onCancelMoveSelected: () => void;
    /** « Qui a trouvé quoi » : code GC -> pseudos d'amis. */
    friendFinds?: Record<string, string[]>;
    /** Signaux de la dernière analyse IA de sortie, par code GC (colonne « Sortie »). */
    outingFlags?: Record<string, OutingPlanCacheFlags>;
    /** Progression de l'analyse des amis (null = inactive). */
    friendFindsProgress?: FriendFindsProgress | null;
    /** Résumé persistant de la dernière analyse terminée. */
    lastAnalysisSummary?: FriendAnalysisSummary | null;
    /** Interrompt l'analyse streaming en cours. */
    onCancelAnalyzeFriendFinds?: () => void;
    /** État des scans par ami (pour le panneau de sortie et la table). */
    friendScans?: FriendZoneScanEntry[];
    /**
     * La sortie en cours, ou `null` hors mode sortie. Source unique du mode :
     * le panneau latéral, le bandeau de restauration et le code couleur du
     * tableau ne s'affichent que si elle existe.
     */
    outing?: FriendOuting | null;
    /**
     * Ouvre une sortie sur la sélection courante. Entrée et sortie du mode sont
     * deux actions distinctes (`onExitOutingMode` pour l'autre sens) : une seule
     * bascule booléenne laissait deux chemins vers la même fermeture.
     */
    onEnterOutingMode?: () => void;
    /** Vrai quand la sortie affichée vient d'être restaurée depuis le stockage. */
    outingRestored?: boolean;
    /** Ferme le bandeau de restauration. */
    onDismissOutingRestored?: () => void;
    /** Liste d'amis du compte (avatars et pseudos du panneau). */
    accountFriends?: GeocachingFriend[];
    /** Vrai pendant le chargement de la liste d'amis. */
    friendsListLoading?: boolean;
    /** Erreur du chargement de la liste d'amis (null si tout va bien). */
    friendsListError?: string | null;
    /** Relance le chargement de la liste d'amis. */
    onReloadFriends?: () => void;
    /**
     * Amis de la sortie, en Set : le tableau mémoïse sur son identité, une
     * dérivation à chaque rendu invaliderait le calcul des couleurs de lignes.
     */
    activeFriends?: Set<string>;
    /** Coche / décoche un ami de la sortie. */
    onToggleActiveFriend?: (friend: string) => void;
    /** Remplace la liste des amis de la sortie (« Tout » / « Rien »). */
    onSetActiveFriends?: (friends: string[]) => void;
    /** Lance l'analyse sur les amis cochés × le périmètre de la sortie. */
    onAnalyzeActiveFriends?: () => void | Promise<void>;
    /** Le périmètre de la sortie devient la sélection courante du tableau. */
    onReplaceOutingCaches?: () => void;
    /** La sélection courante s'ajoute au périmètre. */
    onAddSelectionToOutingCaches?: () => void;
    /** La sélection courante sort du périmètre. */
    onRemoveSelectionFromOutingCaches?: () => void;
    /** Le périmètre redevient « toute la zone ». */
    onResetOutingCachesToZone?: () => void;
    /** Filtre de table du mode sortie. */
    friendFilter?: FriendFilter;
    /** Change le filtre de table. */
    onFriendFilterChange?: (filter: FriendFilter) => void;
    /** Groupes d'amis enregistrés (panneau de sortie). */
    friendGroups?: FriendGroup[];
    /** Emmène les membres d'un groupe. */
    onApplyFriendGroup?: (name: string) => void;
    /** Enregistre les amis cochés sous ce nom de groupe. */
    onSaveFriendGroup?: (name: string) => void;
    /** Supprime un groupe. */
    onDeleteFriendGroup?: (name: string) => void;
    /** Exporte la matrice « qui a trouvé quoi » de la sortie en CSV. */
    onExportOutingCsv?: () => void;
    /** Noms de toutes les sorties enregistrées de la zone. */
    outingNames?: string[];
    /** Bascule le mode sur une autre sortie enregistrée. */
    onSwitchOuting?: (name: string) => void;
    /** Enregistre la sortie courante sous un nom. */
    onSaveOutingAs?: (name: string) => void;
    /** Supprime une sortie enregistrée de la zone. */
    onDeleteOuting?: (name: string) => void;
    /** Backend injoignable : le panneau affiche le bandeau « hors ligne ». */
    backendOffline?: boolean;
    /** Sonde le backend pour tenter de revenir en ligne. */
    onRetryConnection?: () => void;
    /** Termine la sortie. */
    onExitOutingMode?: () => void;
    showImportAroundDialog: boolean;
    importAroundDialogInitialCenter?: ImportAroundCenter;
    onImportAroundDialogImport: (request: ImportAroundRequest, onProgress?: (percentage: number, message: string) => void) => Promise<void>;
    onCancelImportAroundDialog: () => void;
}

export const ZoneGeocachesView: React.FC<ZoneGeocachesViewProps> = props => {
    // Le mode et le filtre se déduisent de la sortie : aucun second champ ne peut
    // diverger d'elle.
    const outing = props.outing ?? null;
    const outingMode = outing !== null;

    // Menu « Importer ▾ » : un seul bouton dans l'en-tête, les quatre sources
    // d'import dans un menu (clic extérieur / Échap pour fermer).
    const [importMenuOpen, setImportMenuOpen] = React.useState(false);
    // <=560px : les contrôles d'import/sortie se replient derrière ce bouton.
    const [showZoneActions, setShowZoneActions] = React.useState(false);
    const importMenuContainerRef = React.useRef<HTMLDivElement | null>(null);
    React.useEffect(() => {
        if (!importMenuOpen) {
            return;
        }
        const onPointerDown = (event: MouseEvent) => {
            const container = importMenuContainerRef.current;
            if (container && !container.contains(event.target as Node)) {
                setImportMenuOpen(false);
            }
        };
        const onKeyDown = (event: KeyboardEvent) => {
            if (event.key === 'Escape') {
                setImportMenuOpen(false);
            }
        };
        document.addEventListener('mousedown', onPointerDown);
        document.addEventListener('keydown', onKeyDown);
        return () => {
            document.removeEventListener('mousedown', onPointerDown);
            document.removeEventListener('keydown', onKeyDown);
        };
    }, [importMenuOpen]);

    const importMenuItems: Array<{ iconClass: string; label: string; title: string; action: () => void }> = [
        { iconClass: 'codicon codicon-file', label: 'Fichier GPX', title: 'Importer des géocaches depuis un fichier GPX', action: props.onOpenImportDialog },
        { iconClass: 'codicon codicon-bookmark', label: 'Bookmark List', title: 'Importer depuis une Bookmark List Geocaching.com', action: props.onOpenBookmarkListDialog },
        { iconClass: 'codicon codicon-search', label: 'Pocket Query', title: 'Importer depuis une Pocket Query Geocaching.com (PQ)', action: props.onOpenPocketQueryDialog },
        { iconClass: 'codicon codicon-location', label: "Autour d'un point ou d'une cache…", title: "Rechercher et importer des géocaches autour d'un point ou d'une cache", action: props.onStartImportAround },
    ];
    // Dans un dossier, les imports visent la zone choisie dans l'en-tête.
    const importZoneId = props.folderZones ? props.importZoneId : props.zoneId;
    const importZoneName = props.zones.find(z => z.id === importZoneId)?.name;
    return (
    <div className='geoapp-zone-view' style={{ display: 'flex', flexDirection: 'column', height: '100%', padding: 8, boxSizing: 'border-box', minWidth: 0 }}>
        <div className='geoapp-zone-view__header'>
            <h3 className='geoapp-zone-view__title' title={props.titleLabel}>
                <span className='codicon codicon-layers' aria-hidden='true' />
                <span className='geoapp-zone-view__title-full'>{props.titleLabel}</span>
                <span className='geoapp-zone-view__title-short'>{props.titleLabel.replace(/^Géocaches - /, '')}</span>
            </h3>
            {props.zoneId !== undefined && props.onOpenZoneMap && (
                <ZoneMapControls
                    mapOpening={props.mapOpening ?? 'automatic'}
                    onMapOpeningChange={mode => props.onMapOpeningChange?.(mode)}
                    onOpenZoneMap={props.onOpenZoneMap}
                />
            )}
            <button
                type='button'
                className='geo-ui-button geo-ui-button--ghost geoapp-zone-view__actions-toggle'
                aria-expanded={showZoneActions}
                aria-label='Import et sortie'
                title='Import et sortie'
                onClick={() => setShowZoneActions(v => !v)}
            >
                <span className='codicon codicon-ellipsis' aria-hidden='true' />
            </button>
            <div className={`geoapp-zone-view__actions${showZoneActions ? ' geoapp-zone-view__actions--open' : ''}`}>
                {props.folderZones && (
                    <label
                        style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: '0.9em' }}
                        title="Un dossier regroupe des zones sans porter de géocaches en propre : les imports vont dans la zone choisie ici."
                    >
                        <span className='codicon codicon-folder-library' aria-hidden='true' />
                        Importer dans
                        <select
                            className='theia-select'
                            value={props.importZoneId ?? ''}
                            disabled={props.folderZones.length === 0}
                            onChange={event => props.onImportZoneChange?.(Number(event.currentTarget.value))}
                        >
                            {props.folderZones.length === 0 && <option value=''>Aucune zone dans le dossier</option>}
                            {props.folderZones.map(zone => (
                                <option key={zone.id} value={zone.id}>{zone.name}</option>
                            ))}
                        </select>
                    </label>
                )}
                <form onSubmit={props.onSubmitAddGeocache} style={{ display: 'flex' }}>
                    <div style={{
                        display: 'flex',
                        alignItems: 'stretch',
                        border: '1px solid var(--theia-input-border)',
                        borderRadius: 3,
                        overflow: 'hidden',
                    }}>
                        <input
                            name='gc_code'
                            placeholder='Code GC (ex: GC12345)'
                            aria-label="Code GC à importer dans cette zone"
                            title="Entrez un code GC pour l'importer dans cette zone"
                            disabled={props.isAddingGeocache}
                            style={{
                                width: 180,
                                padding: '4px 8px',
                                border: 'none',
                                outline: 'none',
                                background: 'var(--theia-input-background)',
                                color: 'var(--theia-input-foreground)',
                            }}
                        />
                        <button
                            type='submit'
                            className='theia-button'
                            disabled={props.isAddingGeocache}
                            aria-busy={props.isAddingGeocache}
                            title={props.isAddingGeocache ? 'Import en cours…' : 'Importer cette géocache dans la zone'}
                            style={{
                                borderRadius: 0,
                                margin: 0,
                                border: 'none',
                                borderLeft: '1px solid var(--theia-input-border)',
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: 6,
                            }}
                        >
                            {props.isAddingGeocache && (
                                <span className='geoapp-gc-action-btn__spinner' aria-hidden='true' />
                            )}
                            {props.isAddingGeocache ? 'Import en cours…' : 'Importer'}
                        </button>
                    </div>
                </form>
                <div ref={importMenuContainerRef} style={{ position: 'relative' }}>
                    <button
                        className='theia-button secondary'
                        onClick={() => setImportMenuOpen(open => !open)}
                        aria-expanded={importMenuOpen}
                        aria-haspopup='menu'
                        title="Importer des géocaches : GPX, Bookmark List, Pocket Query ou autour d'un point"
                    >
                        Importer <span className='codicon codicon-chevron-down' aria-hidden='true' />
                    </button>
                    {importMenuOpen && (
                        <div
                            role='menu'
                            style={{
                                position: 'absolute',
                                top: '100%',
                                right: 0,
                                marginTop: 4,
                                minWidth: 230,
                                border: '1px solid var(--theia-panel-border)',
                                background: 'var(--theia-editor-background)',
                                borderRadius: 3,
                                zIndex: 20,
                                boxShadow: '0 4px 12px rgba(0,0,0,0.35)',
                                padding: 4,
                            }}
                        >
                            {importMenuItems.map(item => (
                                <button
                                    key={item.label}
                                    role='menuitem'
                                    className='geoapp-import-menu-item'
                                    title={item.title}
                                    onClick={() => {
                                        setImportMenuOpen(false);
                                        item.action();
                                    }}
                                >
                                    <span className={item.iconClass} aria-hidden='true' />
                                    {item.label}
                                </button>
                            ))}
                        </div>
                    )}
                </div>
                {(outingMode ? props.onExitOutingMode : props.onEnterOutingMode) && (
                    <button
                        className={`theia-button${outingMode ? '' : ' secondary'}`}
                        onClick={() => (outingMode ? props.onExitOutingMode?.() : props.onEnterOutingMode?.())}
                        title={outingMode
                            ? 'Quitter le mode sortie (la sortie reste enregistrée)'
                            : 'Préparer une sortie entre amis (les caches sélectionnées en définissent le périmètre)'}
                    >
                        <span className='codicon codicon-organization' aria-hidden='true' /> Sortie
                    </button>
                )}
            </div>
        </div>

        {/* Sortie retrouvée dans le stockage : le mode s'est réactivé tout seul,
            il faut le dire — sinon la table filtre et colore sans raison apparente. */}
        {outing && props.outingRestored && (
            <div style={{
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                padding: '6px 10px',
                marginBottom: 8,
                borderRadius: 4,
                border: '1px solid var(--theia-panel-border)',
                borderLeft: '3px solid var(--theia-charts-blue)',
                background: 'var(--theia-editor-background)',
                fontSize: '0.85em',
            }}>
                <span className='codicon codicon-history' />
                <span>
                    Sortie en cours restaurée
                    {outing.friends.length > 0 && ` — ${outing.friends.length} ami(s)`}
                    {outing.gcCodes.length > 0
                        ? `, ${outing.gcCodes.length} cache(s) au périmètre`
                        : ', toute la zone'}
                </span>
                <span style={{ flex: 1 }} />
                <button
                    className='theia-button secondary'
                    onClick={props.onDismissOutingRestored}
                    title='Masquer ce message'
                    style={{ padding: '2px 8px' }}
                >
                    <span className='codicon codicon-close' />
                </button>
            </div>
        )}

        {/* Tableau à gauche, panneau de sortie à droite. Le panneau reste monté
            même pendant un chargement ou sur une zone vide : il porte le mode, qui
            ne dépend pas de ce que le tableau a à afficher. */}
        <div style={{ display: 'flex', flex: 1, minHeight: 0 }}>
            <div style={{ display: 'flex', flexDirection: 'column', flex: 1, minWidth: 0, minHeight: 0, position: 'relative' }}>
            {/* Le tableau ne se démonte qu'au tout premier chargement (zone sans
                données en mémoire). Pendant un rechargement déclenché par une
                action de la page, il reste monté — sinon tri, filtres, sélection
                et scroll seraient perdus à chaque ajout/suppression/import. Un
                badge non bloquant signale que les données affichées se rafraîchissent. */}
            {props.loading && (
                <div
                    style={{
                        position: 'absolute',
                        top: 8,
                        right: 12,
                        zIndex: 5,
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 6,
                        padding: '3px 10px',
                        borderRadius: 10,
                        border: '1px solid var(--theia-panel-border)',
                        background: 'var(--theia-editor-background)',
                        fontSize: '0.8em',
                        boxShadow: '0 2px 6px rgba(0,0,0,0.25)',
                        pointerEvents: 'none',
                    }}
                    role='status'
                    aria-live='polite'
                >
                    <span className='geoapp-gc-action-btn__spinner' aria-hidden='true' />
                    Mise à jour…
                </div>
            )}
            {props.loading && props.rows.length === 0 ? (
                <div style={{ display: 'flex', flex: 1 }}>
                    <LoadingState fullHeight />
                </div>
            ) : props.rows.length === 0 ? (
                <div style={{ display: 'flex', flex: 1 }}>
                    <EmptyState
                        fullHeight
                        icon='fa-map-o'
                        title='Aucune géocache dans cette zone'
                        description='Utilisez le formulaire ci-dessus pour importer des géocaches.'
                    />
                </div>
            ) : (
                <GeocachesTable
                    data={props.rows}
                    onRowClick={props.onRowClick}
                    onDeleteSelected={props.onDeleteSelected}
                    onRefreshSelected={props.onRefreshSelected}
                    onLogSelected={props.onLogSelected}
                    onCopySelected={props.onCopySelected}
                    onMoveSelected={props.onMoveSelected}
                    onApplyPluginSelected={props.onApplyPluginSelected}
                    onAnalyzeWithAiSelected={props.onAnalyzeWithAiSelected}
                    analyzingWithAi={props.analyzingWithAi}
                    onStartOutingWithSelection={props.onStartOutingWithSelection}
                    onAddSelectionToOuting={props.onAddSelectionToOuting}
                    onExportGpxSelected={props.onExportGpxSelected}
                    exportingGpx={props.exportingGpx}
                    onDelete={geocache => props.onDelete(geocache)}
                    pendingDeleteIds={props.pendingDeleteIds}
                    onRefresh={props.onRefresh}
                    onMove={props.onMove}
                    onCopy={props.onCopy}
                    onImportAround={props.onImportAround}
                    zones={props.zones}
                    currentZoneId={props.currentZoneId}
                    visibleColumnIds={props.tableVisibleColumnIds}
                    onVisibleColumnIdsChange={props.onTableVisibleColumnIdsChange}
                    sorting={props.tableSorting}
                    onSortingChange={props.onTableSortingChange}
                    distanceOrigin={props.distanceOrigin}
                    onSetDistanceOrigin={props.onSetDistanceOrigin}
                    onClearDistanceOrigin={props.onClearDistanceOrigin}
                    onFilteredDataChange={props.onFilteredDataChange}
                    onSelectionChange={props.onSelectionChange}
                    selectedGeocacheIds={props.selectedGeocacheIds}
                    appliedSearchQuery={props.appliedSearchQuery}
                    friendFinds={props.friendFinds}
                    friendScans={props.friendScans}
                    activeFriends={props.activeFriends}
                    /* Le mode se transmet tel quel : c'est la table qui décide de
                       ce qu'il change (colonne « 👥 », couleurs, filtres, marqueur
                       de périmètre), sans que la vue ait à neutraliser chaque prop. */
                    outingMode={outingMode}
                    outingGcCodes={outing?.gcCodes}
                    friendFilter={props.friendFilter}
                    onFriendFilterChange={props.onFriendFilterChange}
                    outingFlags={props.outingFlags}
                />
            )}
            </div>

            {outing && (
                <FriendOutingSidePanel
                    outing={outing}
                    rows={props.rows}
                    accountFriends={props.accountFriends ?? []}
                    friendsLoading={props.friendsListLoading}
                    friendsError={props.friendsListError ?? null}
                    onReloadFriends={props.onReloadFriends}
                    activeFriends={props.activeFriends ?? new Set()}
                    onToggleFriend={props.onToggleActiveFriend ?? (() => undefined)}
                    onSetFriends={props.onSetActiveFriends ?? (() => undefined)}
                    friendFinds={props.friendFinds ?? {}}
                    friendScans={props.friendScans ?? []}
                    selectedGeocacheIds={props.selectedGeocacheIds ?? []}
                    onReplaceCachesWithSelection={props.onReplaceOutingCaches ?? (() => undefined)}
                    onAddSelectionToCaches={props.onAddSelectionToOutingCaches ?? (() => undefined)}
                    onRemoveSelectionFromCaches={props.onRemoveSelectionFromOutingCaches ?? (() => undefined)}
                    onResetCachesToZone={props.onResetOutingCachesToZone ?? (() => undefined)}
                    onAnalyze={() => { void props.onAnalyzeActiveFriends?.(); }}
                    progress={props.friendFindsProgress ?? null}
                    onCancelAnalyze={props.onCancelAnalyzeFriendFinds ?? (() => undefined)}
                    lastAnalysisSummary={props.lastAnalysisSummary ?? null}
                    friendFilter={props.friendFilter ?? 'none'}
                    onFriendFilterChange={props.onFriendFilterChange ?? (() => undefined)}
                    friendGroups={props.friendGroups ?? []}
                    onApplyGroup={props.onApplyFriendGroup ?? (() => undefined)}
                    onSaveGroup={props.onSaveFriendGroup ?? (() => undefined)}
                    onDeleteGroup={props.onDeleteFriendGroup ?? (() => undefined)}
                    outingNames={props.outingNames ?? []}
                    onSwitchOuting={props.onSwitchOuting ?? (() => undefined)}
                    onSaveOutingAs={props.onSaveOutingAs ?? (() => undefined)}
                    onDeleteOuting={props.onDeleteOuting ?? (() => undefined)}
                    backendOffline={props.backendOffline === true}
                    onRetryConnection={props.onRetryConnection}
                    onExportCsv={props.onExportOutingCsv}
                    onOpenGeocache={props.onRowClick}
                    onExit={props.onExitOutingMode ?? (() => undefined)}
                />
            )}
        </div>

        {props.showImportDialog && importZoneId && (
            <ImportGpxDialog
                zoneId={importZoneId}
                onImport={props.onImportGpx}
                onCancel={props.onCancelImportDialog}
                onCancelImport={props.onCancelImport}
                isImporting={props.isImporting}
            />
        )}

        {props.showBookmarkListDialog && importZoneId && (
            <ImportBookmarkListDialog
                zoneId={importZoneId}
                zoneName={importZoneName}
                backendUrl={props.backendUrl}
                onImport={props.onImportBookmarkList}
                onCancel={props.onCancelBookmarkListDialog}
                onCancelImport={props.onCancelImport}
                isImporting={props.isImporting}
            />
        )}

        {props.showPocketQueryDialog && importZoneId && (
            <ImportPocketQueryDialog
                zoneId={importZoneId}
                zoneName={importZoneName}
                backendUrl={props.backendUrl}
                onImport={props.onImportPocketQuery}
                onCancel={props.onCancelPocketQueryDialog}
                onCancelImport={props.onCancelImport}
                isImporting={props.isImporting}
            />
        )}

        {props.copySelectedDialog && props.zoneId && (
            <MoveGeocacheDialog
                geocacheCount={props.copySelectedDialog.geocacheIds.length}
                currentZoneId={props.zoneId}
                zones={props.zones}
                onMove={props.onConfirmCopySelected}
                onCancel={props.onCancelCopySelected}
                title='Copier les geocaches vers une zone'
                actionLabel='Copier'
            />
        )}

        {props.moveSelectedDialog && props.zoneId && (
            <MoveGeocacheDialog
                geocacheCount={props.moveSelectedDialog.geocacheIds.length}
                currentZoneId={props.zoneId}
                zones={props.zones}
                onMove={props.onConfirmMoveSelected}
                onCancel={props.onCancelMoveSelected}
                title='Deplacer les geocaches vers une zone'
                actionLabel='Deplacer'
            />
        )}

        {props.showImportAroundDialog && importZoneId && (
            <ImportAroundDialog
                zoneId={importZoneId}
                zoneName={importZoneName}
                initialCenter={props.importAroundDialogInitialCenter}
                onImport={props.onImportAroundDialogImport}
                onCancel={props.onCancelImportAroundDialog}
                isImporting={props.isImporting}
            />
        )}

    </div>
    );
};
