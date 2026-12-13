import * as React from 'react';
import { getAttributeIconUrl } from './geocache-attributes-icons-data';
import {
    GeocacheAttribute,
    GeocacheChecker,
    GeocacheDto,
    GeocacheSolvedStatus
} from './geocache-details-types';
import {
    GeoAppChatProfile,
    GeoAppChatWorkflowKind,
    GeoAppChatWorkflowProfile
} from './geoapp-chat-agent';
import { ContextMenu, ContextMenuItem, handleMenuArrowKeys } from './context-menu';
import { CollapsibleSectionProps, GeocacheSection } from './geocache-section';
import { buildOwnerMessageUrl, buildOwnerProfileUrl, openExternalUrl } from './geocaching-owner-links';
import { GeocacheDetailsHeaderAction } from './geocache-details-header-actions';
import { LogsRecentSummary, LogSummaryEntry } from './geocache-logs-summary';
import { GeocacheIcon } from './geocache-icon';
import { IconButton } from 'geoapp-ui';
import '../../src/browser/style/geocache-details-header.css';

type ArchiveStatus = 'synced' | 'needs_sync' | 'none' | 'loading';

type ChatProfileOption = {
    value: GeoAppChatWorkflowProfile;
    label: string;
    description?: string;
};

/** Ferme un menu déroulant au clic hors de `ref` et à la touche Échap. */
function useMenuDismiss(isOpen: boolean, ref: React.RefObject<HTMLElement | null>, close: () => void): void {
    const closeRef = React.useRef(close);
    closeRef.current = close;
    React.useEffect(() => {
        if (!isOpen) { return; }
        const handleClickOutside = (event: MouseEvent): void => {
            if (ref.current && !ref.current.contains(event.target as Node)) {
                closeRef.current();
            }
        };
        const handleKeyDown = (event: KeyboardEvent): void => {
            if (event.key === 'Escape') { closeRef.current(); }
        };
        document.addEventListener('mousedown', handleClickOutside);
        document.addEventListener('keydown', handleKeyDown);
        return () => {
            document.removeEventListener('mousedown', handleClickOutside);
            document.removeEventListener('keydown', handleKeyDown);
        };
    }, [isOpen, ref]);
}

interface GeocacheDetailsHeaderProps {
    geocacheData: GeocacheDto;
    notesCount?: number;
    chatWorkflowPreview: GeoAppChatWorkflowKind;
    chatProfilePreview: GeoAppChatProfile;
    chatProfileOverride: GeoAppChatWorkflowProfile;
    effectiveChatProfile: GeoAppChatProfile;
    chatProfileOverrideLabel: string;
    isChatRoutingPreviewLoading: boolean;
    isChatProfileMenuOpen: boolean;
    chatProfileOptions: ChatProfileOption[];
    archiveStatus: ArchiveStatus;
    archiveUpdatedAt?: string;
    isSyncingArchive: boolean;
    onSolveFormula: () => void | Promise<void>;
    onAnalyzePage: () => void | Promise<void>;
    onAnalyzeCode: () => void | Promise<void>;
    onAnalyzeWithPlugins: () => void | Promise<void>;
    onOpenGridPuzzle: () => void | Promise<void>;
    onOpenAiChat: () => void | Promise<void>;
    onOpenFreeChat: () => void | Promise<void>;
    onToggleChatProfileMenu: (event: React.MouseEvent<HTMLButtonElement>) => void;
    onSelectChatProfileOverride: (profile: GeoAppChatWorkflowProfile) => void;
    onCloseChatProfileMenu: () => void;
    onOpenLogs: () => void;
    onOpenLogEditor: () => void;
    onOpenNotes: () => void;
    onForceSyncArchive: () => void | Promise<void>;
    /**
     * Va chercher le GUID du propriétaire quand il manque en base (géocaches
     * importées avant son introduction). Appelé à l'ouverture du menu, pas au
     * clic : ouvrir une fenêtre après un `await` serait bloqué par le navigateur.
     */
    onResolveOwnerGuid?: () => Promise<string | undefined>;
    /** Ouverture des liens Geocaching du propriétaire ; par défaut, un onglet externe. */
    onOpenOwnerUrl?: (url: string) => void;
    onRefresh?: () => void | Promise<void>;
    /** Rafraîchissement en cours : le bouton porte l'état (icône animée) au lieu d'une notification. */
    isRefreshing?: boolean;
    /** Ouvre la fiche publique de la géocache (geocacheData.url), mini-browser ou externe selon la préférence. */
    onOpenGeocachePage?: () => void;
    extraActions?: GeocacheDetailsHeaderAction[];
    /** Navigation ‹ › dans la zone (index 0-based ; -1/absent = pas de navigation). */
    zoneNavIndex?: number;
    zoneNavTotal?: number;
    zoneNavPreviousName?: string;
    zoneNavNextName?: string;
    onNavigateZonePrevious?: () => void;
    onNavigateZoneNext?: () => void;
    /** Change le statut de résolution depuis le badge du header. */
    onUpdateSolvedStatus?: (status: GeocacheSolvedStatus) => void | Promise<void>;
    /** Sommaire de la fiche, rendu en tête de la barre d'outils sticky. */
    navigation?: React.ReactNode;
}

export const GeocacheDetailsHeader: React.FC<GeocacheDetailsHeaderProps> = ({
    geocacheData,
    notesCount,
    chatWorkflowPreview,
    chatProfilePreview,
    chatProfileOverride,
    effectiveChatProfile,
    chatProfileOverrideLabel,
    isChatRoutingPreviewLoading,
    isChatProfileMenuOpen,
    chatProfileOptions,
    archiveStatus,
    archiveUpdatedAt,
    isSyncingArchive,
    onSolveFormula,
    onAnalyzePage,
    onAnalyzeCode,
    onAnalyzeWithPlugins,
    onOpenGridPuzzle,
    onOpenAiChat,
    onOpenFreeChat,
    onToggleChatProfileMenu,
    onSelectChatProfileOverride,
    onCloseChatProfileMenu,
    onOpenLogs,
    onOpenLogEditor,
    onOpenNotes,
    onForceSyncArchive,
    onResolveOwnerGuid,
    onOpenOwnerUrl,
    onRefresh,
    isRefreshing = false,
    onOpenGeocachePage,
    extraActions = [],
    zoneNavIndex,
    zoneNavTotal,
    zoneNavPreviousName,
    zoneNavNextName,
    onNavigateZonePrevious,
    onNavigateZoneNext,
    onUpdateSolvedStatus,
    navigation
}) => {
    const [isAnalyzeMenuOpen, setIsAnalyzeMenuOpen] = React.useState(false);
    const analyzeMenuRef = React.useRef<HTMLDivElement>(null);
    const chatProfileMenuRef = React.useRef<HTMLDivElement>(null);
    useMenuDismiss(isAnalyzeMenuOpen, analyzeMenuRef, () => setIsAnalyzeMenuOpen(false));
    useMenuDismiss(isChatProfileMenuOpen, chatProfileMenuRef, onCloseChatProfileMenu);

    // --- Menu « Plus d'actions » (rafraîchir, GC.com, archive) ---
    const [isMoreMenuOpen, setIsMoreMenuOpen] = React.useState(false);
    const moreMenuRef = React.useRef<HTMLDivElement>(null);
    useMenuDismiss(isMoreMenuOpen, moreMenuRef, () => setIsMoreMenuOpen(false));
    const isArchiveBusy = archiveStatus === 'loading' || isSyncingArchive;
    const isMoreBusy = isRefreshing || isSyncingArchive;

    // --- Badge statut de résolution (menu Non résolu / En cours / Résolu) ---
    const solvedStatus = geocacheData.solved ?? 'not_solved';
    const [solvedMenuOpen, setSolvedMenuOpen] = React.useState(false);
    const solvedMenuRef = React.useRef<HTMLDivElement>(null);
    useMenuDismiss(solvedMenuOpen, solvedMenuRef, () => setSolvedMenuOpen(false));

    const solvedMeta: Record<GeocacheSolvedStatus, { label: string; iconClass: string; color: string; filled: boolean }> = {
        solved: { label: 'Résolu', iconClass: 'codicon codicon-check', color: 'var(--theia-charts-green, #10b981)', filled: true },
        in_progress: { label: 'En cours', iconClass: 'codicon codicon-clock', color: 'var(--theia-charts-orange, #d18616)', filled: true },
        not_solved: { label: 'Non résolu', iconClass: 'codicon codicon-circle-outline', color: 'var(--theia-descriptionForeground)', filled: false },
    };
    const solvedOptions: { value: GeocacheSolvedStatus; label: string; iconClass: string }[] = [
        { value: 'not_solved', label: 'Non résolu', iconClass: 'codicon codicon-circle-outline' },
        { value: 'in_progress', label: 'En cours', iconClass: 'codicon codicon-clock' },
        { value: 'solved', label: 'Résolu', iconClass: 'codicon codicon-check' },
    ];
    const solvedBadge = solvedMeta[solvedStatus];

    // --- Menu du proprietaire (message / fiche sur Geocaching.com) ---
    const ownerName = (geocacheData.owner || '').trim();
    const [ownerMenuPosition, setOwnerMenuPosition] = React.useState<{ x: number; y: number } | null>(null);
    const [resolvedOwnerGuid, setResolvedOwnerGuid] = React.useState<string | undefined>(undefined);
    const [ownerLookup, setOwnerLookup] = React.useState<'idle' | 'resolving' | 'missing'>('idle');

    // Changement de geocache : le GUID rapatrie ne vaut plus rien.
    React.useEffect(() => {
        setOwnerMenuPosition(null);
        setResolvedOwnerGuid(undefined);
        setOwnerLookup('idle');
    }, [geocacheData.gc_code]);

    const ownerGuid = geocacheData.owner_guid || resolvedOwnerGuid;
    const ownerProfileUrl = buildOwnerProfileUrl(ownerName, ownerGuid);
    const ownerMessageUrl = buildOwnerMessageUrl(ownerGuid, geocacheData.gc_code);

    const openOwnerMenu = (event: React.MouseEvent | React.KeyboardEvent, anchor?: HTMLElement | null): void => {
        event.preventDefault();
        event.stopPropagation();
        const mouse = event as React.MouseEvent;
        if (typeof mouse.clientX === 'number' && mouse.clientX > 0) {
            setOwnerMenuPosition({ x: mouse.clientX, y: mouse.clientY });
        } else {
            const rect = anchor?.getBoundingClientRect();
            setOwnerMenuPosition({ x: rect?.left ?? 0, y: (rect?.bottom ?? 0) + 2 });
        }
        // Le GUID est rapatrie des l'ouverture du menu : au moment du clic sur
        // l'item, `window.open` doit rester dans le geste utilisateur, sinon le
        // navigateur bloque l'onglet.
        if (!ownerGuid && ownerLookup === 'idle' && onResolveOwnerGuid) {
            setOwnerLookup('resolving');
            onResolveOwnerGuid().then(
                guid => {
                    setResolvedOwnerGuid(guid);
                    setOwnerLookup(guid ? 'idle' : 'missing');
                },
                () => setOwnerLookup('missing')
            );
        }
    };

    const openOwnerUrl = (url: string): void => {
        if (onOpenOwnerUrl) { onOpenOwnerUrl(url); } else { openExternalUrl(url); }
    };

    const isResolvingOwner = ownerLookup === 'resolving';
    const ownerMenuItems: ContextMenuItem[] = [
        {
            label: isResolvingOwner
                ? 'Recherche du profil...'
                : ownerMessageUrl
                    ? `Envoyer un message à propos de ${geocacheData.gc_code || 'cette cache'}`
                    : 'Message indisponible (profil introuvable)',
            iconClass: 'codicon codicon-mail',
            disabled: !ownerMessageUrl,
            action: () => { if (ownerMessageUrl) { openOwnerUrl(ownerMessageUrl); } }
        },
        {
            label: 'Ouvrir sa fiche',
            iconClass: 'codicon codicon-person',
            disabled: !ownerProfileUrl,
            action: () => { if (ownerProfileUrl) { openOwnerUrl(ownerProfileUrl); } }
        }
    ];

    // Active un item de menu au clavier (Enter / Espace), comme un clic.
    const handleMenuItemKeyDown = (event: React.KeyboardEvent, activate: () => void): void => {
        if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            activate();
        }
    };

    const analyzeActions: { label: string; iconClass: string; title: string; action: () => void; disabled?: boolean }[] = [
        { label: 'Résoudre formules', iconClass: 'codicon codicon-symbol-operator', title: 'Ouvrir le Formula Solver', action: () => { void onSolveFormula(); } },
        { label: 'Analyse page', iconClass: 'codicon codicon-file', title: 'Lancer l\'analyse complete de la page', action: () => { void onAnalyzePage(); } },
        { label: 'Analyse code', iconClass: 'codicon codicon-search', title: 'Analyser le texte avec Metasolver', action: () => { void onAnalyzeCode(); } },
        { label: 'Analyse plugins', iconClass: 'codicon codicon-extensions', title: 'Analyser cette geocache avec les plugins', action: () => { void onAnalyzeWithPlugins(); } },
        { label: 'Grilles', iconClass: 'codicon codicon-layout', title: "Ouvrir l'atelier de grilles pour cette géocache", action: () => { void onOpenGridPuzzle(); } },
        ...extraActions.map(action => ({
            label: action.label,
            iconClass: 'codicon codicon-zap',
            title: action.title || action.label,
            action: () => { void action.execute({ geocacheData }); },
            disabled: action.isEnabled ? !action.isEnabled({ geocacheData }) : false,
        })),
    ];

    const toolbarBtnStyle: React.CSSProperties = { fontSize: 12, padding: '4px 10px', whiteSpace: 'nowrap' };
    const pillBtnStyle: React.CSSProperties = { ...toolbarBtnStyle, borderRadius: 0, border: '1px solid var(--theia-panel-border)', marginLeft: -1 };
    const pillFirstStyle: React.CSSProperties = { ...pillBtnStyle, borderTopLeftRadius: 4, borderBottomLeftRadius: 4, marginLeft: 0 };
    const pillLastStyle: React.CSSProperties = { ...pillBtnStyle, borderTopRightRadius: 4, borderBottomRightRadius: 4 };
    const tbIconBtn: React.CSSProperties = { display: 'flex', alignItems: 'center', gap: 6 };
    const moreMenuItemStyle: React.CSSProperties = {
        display: 'flex', alignItems: 'center', gap: 8, width: '100%',
        textAlign: 'left', border: 'none', padding: '7px 12px', fontSize: 12,
    };
    const vSep: React.CSSProperties = { width: 1, height: 20, background: 'var(--theia-panel-border)', margin: '0 2px', flexShrink: 0 };

    const infoSep = <span style={{ opacity: 0.4 }} aria-hidden='true'>·</span>;

    // Bouton de la moitié principale du split Chat IA (fond/hover : .geoapp-gcd-split-btn)
    const splitMainStyle: React.CSSProperties = {
        ...toolbarBtnStyle,
        ...tbIconBtn,
        border: 'none',
        borderRight: '1px solid rgba(0,0,0,0.18)',
        cursor: 'pointer',
    };
    // Moitié droite (▾) du split
    const splitArrowStyle: React.CSSProperties = {
        border: 'none',
        padding: '4px 8px',
        cursor: 'pointer',
        display: 'flex',
        alignItems: 'center',
    };

    {/*
     * Fragment sans wrapper : les trois blocs (titre, barre d'outils sticky, ligne
     * d'info) deviennent des enfants directs du conteneur flex de la vue. La barre
     * peut ainsi coller sur toute la hauteur de la fiche, au lieu d'être contrainte
     * à un petit parent ~150px.
     */}
    return (
        <>
            <div className='geoapp-gcd-identity' data-gcd-target='top' tabIndex={-1}>
                <GeocacheIcon type={geocacheData.type || ''} size={30} />
                <h2>{geocacheData.name}</h2>
            </div>

            {/* Ligne d'info : l'identité (code, type, D/T, propriétaire) puis les statuts.
                Les actions vivent dans le menu « ⋯ » de la barre ; deux raccourcis restent ici, portés
                par l'info elle-même : le code GC ouvre la fiche Geocaching.com, la pastille
                « Non archivée » lance la synchronisation. */}
            <div className='geoapp-gcd-meta'>
                {geocacheData.url && onOpenGeocachePage ? (
                    <button
                        type='button'
                        className='geoapp-gcd-code-link'
                        onClick={onOpenGeocachePage}
                        title='Ouvrir la fiche sur Geocaching.com'
                        aria-label={`${geocacheData.gc_code} — ouvrir la fiche sur Geocaching.com`}
                    >
                        <span>{geocacheData.gc_code}</span>
                        <span className='codicon codicon-link-external' aria-hidden='true' />
                    </button>
                ) : (
                    <span style={{ fontWeight: 600 }}>{geocacheData.gc_code}</span>
                )}
                {geocacheData.type ? (
                    <>
                        {infoSep}
                        <span style={{ opacity: 0.7 }}>{geocacheData.type}</span>
                    </>
                ) : undefined}
                {infoSep}
                {ownerName ? (
                    <span style={{ opacity: 0.7, display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                        Par
                        <span
                            role='button'
                            tabIndex={0}
                            aria-haspopup='menu'
                            onClick={(e) => openOwnerMenu(e, e.currentTarget)}
                            onContextMenu={(e) => openOwnerMenu(e, e.currentTarget)}
                            onKeyDown={(e) => {
                                if (e.key === 'Enter' || e.key === ' ') {
                                    openOwnerMenu(e, e.currentTarget);
                                }
                            }}
                            title={`${ownerName} — clic pour le contacter ou ouvrir sa fiche sur Geocaching.com`}
                            style={{
                                cursor: 'pointer',
                                textDecoration: 'underline dotted',
                                textUnderlineOffset: 3,
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: 4,
                            }}
                        >
                            {ownerName}
                            <span className='codicon codicon-chevron-down' style={{ fontSize: 10, opacity: 0.8 }} aria-hidden='true' />
                        </span>
                    </span>
                ) : (
                    <span style={{ opacity: 0.7 }}>Par Inconnu</span>
                )}
                {ownerMenuPosition ? (
                    <ContextMenu
                        items={ownerMenuItems}
                        x={ownerMenuPosition.x}
                        y={ownerMenuPosition.y}
                        onClose={() => setOwnerMenuPosition(null)}
                    />
                ) : undefined}
                {/* Les statuts forment un groupe distinct, détaché de l'identité. */}
                <span style={{ width: 6 }} aria-hidden='true' />
                {renderFoundBadge(geocacheData)}
                {onUpdateSolvedStatus ? (
                    <span ref={solvedMenuRef} style={{ position: 'relative', display: 'inline-flex' }}>
                        <button
                            type='button'
                            onClick={() => setSolvedMenuOpen(open => !open)}
                            aria-haspopup='menu'
                            aria-expanded={solvedMenuOpen}
                            title='Statut de résolution — cliquer pour changer'
                            style={{
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: 4,
                                borderRadius: 12,
                                padding: '2px 10px',
                                fontSize: 12,
                                fontWeight: 'bold',
                                cursor: 'pointer',
                                border: `1px solid ${solvedBadge.filled ? solvedBadge.color : 'var(--theia-panel-border)'}`,
                                background: solvedBadge.filled ? solvedBadge.color : 'transparent',
                                color: solvedBadge.filled ? 'var(--theia-editor-background)' : solvedBadge.color,
                                opacity: solvedBadge.filled ? 1 : 0.85,
                            }}
                        >
                            <span className={solvedBadge.iconClass} aria-hidden='true' />
                            <span>{solvedBadge.label}</span>
                            <span className='codicon codicon-chevron-down' aria-hidden='true' style={{ fontSize: 9, opacity: 0.8 }} />
                        </button>
                        {solvedMenuOpen && (
                            <div
                                role='menu'
                                aria-label='Statut de résolution'
                                onKeyDown={(e) => handleMenuArrowKeys(e, e.currentTarget)}
                                style={{
                                    position: 'absolute',
                                    top: '100%',
                                    left: 0,
                                    marginTop: 4,
                                    minWidth: 150,
                                    background: 'var(--theia-menu-background)',
                                    border: '1px solid var(--theia-menu-border)',
                                    borderRadius: 4,
                                    boxShadow: '0 4px 12px rgba(0, 0, 0, 0.3)',
                                    zIndex: 100,
                                    padding: '4px 0',
                                }}
                            >
                                {solvedOptions.map(option => (
                                    <button
                                        key={option.value}
                                        type='button'
                                        role='menuitemradio'
                                        aria-checked={solvedStatus === option.value}
                                        className='geoapp-menu-item'
                                        onClick={() => {
                                            setSolvedMenuOpen(false);
                                            if (option.value !== solvedStatus) {
                                                void onUpdateSolvedStatus(option.value);
                                            }
                                        }}
                                        style={{
                                            display: 'flex', alignItems: 'center', gap: 8, width: '100%',
                                            textAlign: 'left', border: 'none', cursor: 'pointer',
                                            padding: '6px 12px', fontSize: '0.9em',
                                        }}
                                    >
                                        <span className={option.iconClass} aria-hidden='true' />
                                        <span style={{ flex: 1 }}>{option.label}</span>
                                        {solvedStatus === option.value ? (
                                            <span className='codicon codicon-check' aria-hidden='true' />
                                        ) : undefined}
                                    </button>
                                ))}
                            </div>
                        )}
                    </span>
                ) : undefined}
                {geocacheData.status === 'archived' && (
                    <span style={{
                        background: 'var(--theia-inputValidation-errorBackground)',
                        color: 'var(--theia-errorForeground)',
                        border: '1px solid var(--theia-inputValidation-errorBorder, var(--theia-errorForeground))',
                        borderRadius: 4,
                        padding: '2px 8px',
                        fontSize: 11,
                        fontWeight: 'bold',
                    }}>
                        <span className='codicon codicon-circle-slash' aria-hidden='true' /> Archivée
                    </span>
                )}
                {geocacheData.status === 'disabled' && (
                    <span style={{
                        background: 'var(--theia-inputValidation-warningBackground)',
                        color: 'var(--theia-warningForeground)',
                        border: '1px solid var(--theia-inputValidation-warningBorder, var(--theia-warningForeground))',
                        borderRadius: 4,
                        padding: '2px 8px',
                        fontSize: 11,
                        fontWeight: 'bold',
                    }}>
                        <span className='codicon codicon-warning' aria-hidden='true' /> Désactivée
                    </span>
                )}
                {/* Seul l'état qui demande une action reste visible ; l'archive à jour se lit dans le menu « ⋯ ». */}
                {archiveStatus === 'needs_sync' ? (
                    <button
                        type='button'
                        className='geoapp-gcd-archive-chip'
                        onClick={() => { void onForceSyncArchive(); }}
                        disabled={isSyncingArchive}
                        aria-busy={isSyncingArchive}
                        title={isSyncingArchive ? "Synchronisation de l'archive en cours…" : 'Archive non synchronisée — cliquer pour la synchroniser'}
                    >
                        <span
                            className={isSyncingArchive ? 'codicon codicon-loading codicon-modifier-spin' : 'codicon codicon-warning'}
                            aria-hidden='true'
                        />
                        <span>{isSyncingArchive ? 'Archivage…' : 'Non archivée'}</span>
                    </button>
                ) : undefined}
            </div>

            {/*
             * Barre d'outils sticky : sur les fiches longues (description + galerie +
             * waypoints), Analyser / Chat IA / Logs restent accessibles sans remonter
             * en haut. Les marges négatives compensent le padding horizontal (16px)
             * du conteneur pour que le fond opaque masque le contenu qui défile
             * dessous, et le padding droit dégage la scrollbar overlay.
             *
             * En panneau étroit, les libellés s'effacent au profit des icônes
             * (requêtes de conteneur sur .geoapp-gcd-toolbar-sticky) pour que la
             * barre tienne sur une ligne au lieu de manger la hauteur utile.
             */}
            <div className='geoapp-gcd-toolbar-sticky'>
            <div className='geoapp-gcd-toolbar'>

                {navigation}

                {/* ── Analyse ── */}
                <div ref={analyzeMenuRef} style={{ position: 'relative' }}>
                    <button
                        className='theia-button secondary'
                        onClick={() => setIsAnalyzeMenuOpen(!isAnalyzeMenuOpen)}
                        style={{ ...toolbarBtnStyle, ...tbIconBtn }}
                        title="Outils d'analyse"
                        aria-haspopup='menu'
                        aria-expanded={isAnalyzeMenuOpen}
                    >
                        <span className='codicon codicon-beaker' aria-hidden='true' />
                        <span className='geoapp-gcd-toolbar__label geoapp-gcd-toolbar__label--primary'>Analyser</span>
                        <span className='codicon codicon-chevron-down' style={{ fontSize: 10, opacity: 0.8 }} aria-hidden='true' />
                    </button>
                    {isAnalyzeMenuOpen && (
                        <div
                            role='menu'
                            aria-label="Outils d'analyse"
                            onKeyDown={(e) => handleMenuArrowKeys(e, e.currentTarget)}
                            style={{
                                position: 'absolute',
                                top: '100%',
                                left: 0,
                                marginTop: 4,
                                minWidth: 200,
                                background: 'var(--theia-menu-background)',
                                border: '1px solid var(--theia-menu-border)',
                                borderRadius: 4,
                                boxShadow: '0 4px 12px rgba(0, 0, 0, 0.3)',
                                zIndex: 100,
                                padding: '4px 0',
                            }}
                        >
                            {analyzeActions.map((item, index) => {
                                const activate = (): void => { if (!item.disabled) { item.action(); setIsAnalyzeMenuOpen(false); } };
                                return (
                                    <div
                                        key={index}
                                        role='menuitem'
                                        tabIndex={item.disabled ? -1 : 0}
                                        aria-disabled={item.disabled}
                                        onClick={activate}
                                        onKeyDown={(e) => handleMenuItemKeyDown(e, activate)}
                                        title={item.title}
                                        className='geoapp-menu-item'
                                        style={{
                                            padding: '7px 12px',
                                            cursor: item.disabled ? 'not-allowed' : 'pointer',
                                            display: 'flex',
                                            alignItems: 'center',
                                            gap: 8,
                                            fontSize: 12,
                                            opacity: item.disabled ? 0.5 : 1,
                                        }}
                                    >
                                        <span className={item.iconClass} aria-hidden='true' />
                                        <span>{item.label}</span>
                                    </div>
                                );
                            })}
                        </div>
                    )}
                </div>

                <div style={vSep} />

                {/* ── Chat IA — split button unifié ── */}
                <div ref={chatProfileMenuRef} style={{ position: 'relative', display: 'inline-flex' }}>
                    {/*
                     * Les deux moitiés partagent la même couleur de fond (theia-button-background)
                     * et sont encadrées par un seul border+border-radius sur le wrapper.
                     * Une fine séparation interne distingue l'action principale du sélecteur de profil.
                     */}
                    <div style={{
                        display: 'inline-flex',
                        border: '1px solid var(--theia-button-background)',
                        borderRadius: 4,
                        overflow: 'hidden',
                    }}>
                        <button
                            className='geoapp-gcd-split-btn'
                            onClick={() => { void onOpenAiChat(); }}
                            style={splitMainStyle}
                            title={`Chat IA dédié à cette géocache — profil : ${effectiveChatProfile}, workflow : ${chatWorkflowPreview}`}
                        >
                            <span className='codicon codicon-comment-discussion' aria-hidden='true' />
                            <span className='geoapp-gcd-toolbar__label geoapp-gcd-toolbar__label--primary'>Chat IA</span>
                            {/* Badge de profil actif */}
                            <span className='geoapp-gcd-toolbar__badge' style={{
                                fontSize: 10,
                                fontWeight: 600,
                                background: 'rgba(0,0,0,0.18)',
                                borderRadius: 3,
                                padding: '1px 5px',
                                letterSpacing: 0.2,
                                opacity: isChatRoutingPreviewLoading ? 0.5 : 1,
                                transition: 'opacity 0.2s',
                            }}>
                                {isChatRoutingPreviewLoading
                                    ? <span className='codicon codicon-loading codicon-modifier-spin' style={{ fontSize: 10 }} aria-hidden='true' />
                                    : effectiveChatProfile}
                            </span>
                        </button>
                        <button
                            className='geoapp-gcd-split-btn'
                            onClick={onToggleChatProfileMenu}
                            style={splitArrowStyle}
                            aria-label={`Choisir le profil de chat IA (actuel : ${chatProfileOverrideLabel})`}
                            aria-haspopup='menu'
                            aria-expanded={isChatProfileMenuOpen}
                            title={`Choisir le profil de chat IA (actuel : ${chatProfileOverrideLabel})`}
                        >
                            <span className='codicon codicon-chevron-down' style={{ fontSize: 11 }} aria-hidden='true' />
                        </button>
                    </div>

                    {/* Menu de sélection du profil IA */}
                    {isChatProfileMenuOpen ? (
                        <div
                            role='menu'
                            aria-label='Profil de chat IA'
                            onKeyDown={(e) => handleMenuArrowKeys(e, e.currentTarget)}
                            style={{
                                position: 'absolute',
                                top: '100%',
                                right: 0,
                                marginTop: 4,
                                minWidth: 200,
                                display: 'flex',
                                flexDirection: 'column',
                                background: 'var(--theia-menu-background)',
                                border: '1px solid var(--theia-menu-border)',
                                borderRadius: 4,
                                boxShadow: '0 4px 12px rgba(0, 0, 0, 0.3)',
                                zIndex: 100,
                                padding: '4px 0',
                            }}
                        >
                            {chatProfileOptions.map(option => {
                                const isSelected = chatProfileOverride === option.value;
                                const autoSuffix = option.value === 'default' ? ` → ${chatProfilePreview}` : '';
                                return (
                                    <div
                                        key={option.value}
                                        role='menuitemradio'
                                        aria-checked={isSelected}
                                        tabIndex={0}
                                        onClick={() => onSelectChatProfileOverride(option.value)}
                                        onKeyDown={(e) => handleMenuItemKeyDown(e, () => onSelectChatProfileOverride(option.value))}
                                        className='geoapp-menu-item'
                                        style={{
                                            fontSize: 12,
                                            padding: '7px 12px',
                                            cursor: 'pointer',
                                            display: 'flex',
                                            alignItems: 'center',
                                            gap: 8,
                                        }}
                                        title={option.value === 'default'
                                            ? `Profil déterminé automatiquement par le workflow (${chatProfilePreview})${option.description ? ` — ${option.description}` : ''}`
                                            : `Forcer le profil ${option.label}${option.description ? ` — ${option.description}` : ''}`}
                                    >
                                        <span
                                            className={isSelected ? 'codicon codicon-circle-filled' : 'codicon codicon-circle-outline'}
                                            style={{ fontSize: 12 }}
                                            aria-hidden='true'
                                        />
                                        <span>{`${option.label}${autoSuffix}`}</span>
                                    </div>
                                );
                            })}
                        </div>
                    ) : undefined}
                </div>

                {/* ── Chat libre ── */}
                <button
                    className='theia-button secondary'
                    onClick={() => { void onOpenFreeChat(); }}
                    style={{ ...toolbarBtnStyle, ...tbIconBtn }}
                    title="Chat libre lié à cette géocache (message modifiable avant envoi, possibilité d'ajouter des images)"
                >
                    <span className='codicon codicon-comment' aria-hidden='true' />
                    <span className='geoapp-gcd-toolbar__label geoapp-gcd-toolbar__label--secondary'>Chat libre</span>
                </button>

                <div style={vSep} />

                {/* ── Pill group : Logs / Loguer / Notes ── */}
                <div style={{ display: 'flex', alignItems: 'stretch' }}>
                    <button
                        className='theia-button secondary'
                        onClick={onOpenLogs}
                        style={{ ...pillFirstStyle, ...tbIconBtn }}
                        title='Voir les logs de cette géocache'
                    >
                        <span className='codicon codicon-list-unordered' aria-hidden='true' />
                        <span className='geoapp-gcd-toolbar__label geoapp-gcd-toolbar__label--secondary'>Logs</span>
                    </button>
                    <button
                        className='theia-button secondary'
                        onClick={onOpenLogEditor}
                        style={{ ...pillBtnStyle, ...tbIconBtn }}
                        title='Rédiger un log pour cette géocache'
                    >
                        <span className='codicon codicon-edit' aria-hidden='true' />
                        <span className='geoapp-gcd-toolbar__label geoapp-gcd-toolbar__label--secondary'>Loguer</span>
                    </button>
                    <button
                        className='theia-button secondary'
                        onClick={onOpenNotes}
                        style={{ ...pillLastStyle, ...tbIconBtn }}
                        title='Notes personnelles sur cette géocache'
                    >
                        <span className='codicon codicon-note' aria-hidden='true' />
                        <span className='geoapp-gcd-toolbar__label geoapp-gcd-toolbar__label--secondary'>Notes</span>
                        {typeof notesCount === 'number' && notesCount > 0 && (
                            <span style={{
                                background: 'var(--theia-badge-background, #0078d4)',
                                color: 'var(--theia-badge-foreground, #fff)',
                                borderRadius: 8,
                                fontSize: 10,
                                fontWeight: 600,
                                lineHeight: 1.4,
                                padding: '1px 5px',
                                marginLeft: 2,
                            }}>
                                {notesCount}
                            </span>
                        )}
                    </button>
                </div>

                <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 6 }}>
                {/* ── Navigation ‹ › dans la zone (ordre gc_code) ── */}
                {typeof zoneNavIndex === 'number' && zoneNavIndex >= 0 && (zoneNavTotal ?? 0) > 1 ? (
                    <div className='geoapp-gcd-zone-nav'>
                        <button
                            type='button'
                            className='geoapp-gcd-zone-nav-btn'
                            onClick={onNavigateZonePrevious}
                            disabled={zoneNavIndex <= 0}
                            title={zoneNavPreviousName ? `Précédente : ${zoneNavPreviousName}` : 'Géocache précédente de la zone'}
                            aria-label='Géocache précédente dans la zone'
                        >
                            <span className='codicon codicon-chevron-left' aria-hidden='true' />
                        </button>
                        <span
                            className='geoapp-gcd-zone-nav-pos'
                            title={`Position dans la zone : ${zoneNavIndex + 1} sur ${zoneNavTotal}`}
                        >
                            {zoneNavIndex + 1}/{zoneNavTotal}
                        </span>
                        <button
                            type='button'
                            className='geoapp-gcd-zone-nav-btn'
                            onClick={onNavigateZoneNext}
                            disabled={zoneNavIndex >= (zoneNavTotal ?? 0) - 1}
                            title={zoneNavNextName ? `Suivante : ${zoneNavNextName}` : 'Géocache suivante de la zone'}
                            aria-label='Géocache suivante dans la zone'
                        >
                            <span className='codicon codicon-chevron-right' aria-hidden='true' />
                        </button>
                    </div>
                ) : undefined}

                {/* ── Plus d'actions : rafraîchir, fiche GC.com, archive ──
                    Dans la barre collante, ces actions restent accessibles en bas de fiche.
                    Le bouton porte l'état « en cours » (icône animée) quand le menu est fermé. */}
                <div ref={moreMenuRef} style={{ position: 'relative' }}>
                    <button
                        className='theia-button secondary'
                        onClick={() => setIsMoreMenuOpen(open => !open)}
                        style={{ ...toolbarBtnStyle, ...tbIconBtn, padding: '4px 8px', minWidth: 0 }}
                        title={isRefreshing ? 'Rafraîchissement en cours…' : isSyncingArchive ? 'Synchronisation de l\'archive en cours…' : 'Plus d\'actions'}
                        aria-label="Plus d'actions"
                        aria-haspopup='menu'
                        aria-expanded={isMoreMenuOpen}
                        aria-busy={isMoreBusy}
                    >
                        <span
                            aria-hidden='true'
                            className={isMoreBusy
                                ? 'codicon codicon-refresh geoapp-gcd-refresh-icon geoapp-gcd-refresh-icon--spinning'
                                : 'codicon codicon-ellipsis'}
                        />
                    </button>
                    {isMoreMenuOpen && (
                        <div
                            role='menu'
                            aria-label="Plus d'actions"
                            onKeyDown={(e) => handleMenuArrowKeys(e, e.currentTarget)}
                            style={{
                                position: 'absolute',
                                top: '100%',
                                right: 0,
                                marginTop: 4,
                                minWidth: 240,
                                background: 'var(--theia-menu-background)',
                                border: '1px solid var(--theia-menu-border)',
                                borderRadius: 4,
                                boxShadow: '0 4px 12px rgba(0, 0, 0, 0.3)',
                                zIndex: 100,
                                padding: '4px 0',
                            }}
                        >
                            {onRefresh ? (
                                <button
                                    type='button'
                                    role='menuitem'
                                    className='geoapp-menu-item'
                                    disabled={isRefreshing}
                                    onClick={() => { setIsMoreMenuOpen(false); void onRefresh(); }}
                                    title='Relire cette géocache sur Geocaching.com'
                                    style={{ ...moreMenuItemStyle, cursor: isRefreshing ? 'wait' : 'pointer', opacity: isRefreshing ? 0.5 : 1 }}
                                >
                                    <span className='codicon codicon-refresh' aria-hidden='true' />
                                    <span>{isRefreshing ? 'Rafraîchissement en cours…' : 'Rafraîchir la géocache'}</span>
                                </button>
                            ) : undefined}
                            {geocacheData.url && onOpenGeocachePage ? (
                                <button
                                    type='button'
                                    role='menuitem'
                                    className='geoapp-menu-item'
                                    onClick={() => { setIsMoreMenuOpen(false); onOpenGeocachePage(); }}
                                    style={moreMenuItemStyle}
                                >
                                    <span className='codicon codicon-link-external' aria-hidden='true' />
                                    <span>Ouvrir sur Geocaching.com</span>
                                </button>
                            ) : undefined}
                            {archiveStatus !== 'none' ? (
                                <button
                                    type='button'
                                    role='menuitem'
                                    className='geoapp-menu-item'
                                    disabled={isArchiveBusy}
                                    onClick={() => { setIsMoreMenuOpen(false); void onForceSyncArchive(); }}
                                    title={getArchiveTooltip(archiveStatus, archiveUpdatedAt)}
                                    style={{ ...moreMenuItemStyle, cursor: isArchiveBusy ? 'wait' : 'pointer', opacity: isArchiveBusy ? 0.5 : 1 }}
                                >
                                    <span className='codicon codicon-archive' aria-hidden='true' />
                                    <span style={{ flex: 1 }}>
                                        {isArchiveBusy
                                            ? 'Synchronisation de l\'archive…'
                                            : archiveStatus === 'synced' ? 'Re-synchroniser l\'archive' : 'Synchroniser l\'archive'}
                                    </span>
                                    {!isArchiveBusy ? (
                                        <span style={{ fontSize: 11, opacity: 0.7 }}>
                                            {archiveStatus === 'synced' ? 'à jour' : 'non synchronisée'}
                                        </span>
                                    ) : undefined}
                                </button>
                            ) : undefined}
                        </div>
                    )}
                </div>
                </div>
            </div>
            </div>

        </>
    );
};

interface GeocacheOverviewSectionProps {
    geocacheData: GeocacheDto;
    coordinatesEditor: React.ReactNode;
    logsSummaryEntries?: LogSummaryEntry[];
    logsSummaryTotalCount?: number;
    isLogsSummaryLoading?: boolean;
    onOpenLogs?: () => void;
}

export const GeocacheOverviewSection: React.FC<GeocacheOverviewSectionProps> = ({
    geocacheData,
    coordinatesEditor,
    logsSummaryEntries,
    logsSummaryTotalCount,
    isLogsSummaryLoading,
    onOpenLogs,
}) => (
    <div className='geoapp-gcd-overview'>
        <GeocacheSection
            title={<><span className='codicon codicon-location geoapp-gcd-section-icon' aria-hidden='true' />Coordonnées</>}
            navigationId='coordinates'
        >
            {coordinatesEditor}
        </GeocacheSection>

        <GeocacheSection title='Statistiques' navigationId='stats'>
            <div className='geoapp-gcd-stats'>
                <div>
                    <div style={{ opacity: 0.7, fontSize: 12, marginBottom: 4 }}>Difficulté</div>
                    <div>{renderStars(geocacheData.difficulty, 'var(--theia-charts-yellow, #fbbf24)')}</div>
                </div>
                <div>
                    <div style={{ opacity: 0.7, fontSize: 12, marginBottom: 4 }}>Terrain</div>
                    <div>{renderStars(geocacheData.terrain, 'var(--theia-charts-green, #10b981)')}</div>
                </div>
                <div>
                    <div style={{ opacity: 0.7, fontSize: 12, marginBottom: 4 }}>Taille</div>
                    <div>{geocacheData.size || '—'}</div>
                </div>
                <div>
                    <div style={{ opacity: 0.7, fontSize: 12, marginBottom: 4 }}>Favoris</div>
                    <div>{geocacheData.favorites_count ?? '—'}</div>
                </div>
                {typeof geocacheData.logs_count === 'number' ? (
                    <div>
                        <div style={{ opacity: 0.7, fontSize: 12, marginBottom: 4 }}>Logs</div>
                        <div>{geocacheData.logs_count}</div>
                    </div>
                ) : undefined}
                {geocacheData.placed_at ? (
                    <div>
                        <div style={{ opacity: 0.7, fontSize: 12, marginBottom: 4 }}>Placée le</div>
                        <div>{formatShortDate(geocacheData.placed_at) ?? geocacheData.placed_at}</div>
                    </div>
                ) : undefined}
            </div>

            {(logsSummaryEntries && logsSummaryEntries.length > 0) || isLogsSummaryLoading ? (
                <LogsRecentSummary
                    entries={logsSummaryEntries ?? []}
                    totalCount={logsSummaryTotalCount ?? 0}
                    isLoading={isLogsSummaryLoading ?? false}
                    onOpenLogs={onOpenLogs}
                />
            ) : undefined}

            {geocacheData.attributes && geocacheData.attributes.length > 0 ? (
                <div>
                    <div style={{ opacity: 0.7, fontSize: 12, marginBottom: 8 }}>Attributs</div>
                    {renderAttributes(geocacheData.attributes)}
                </div>
            ) : undefined}
        </GeocacheSection>
    </div>
);

interface GeocacheHintsSectionProps extends CollapsibleSectionProps {
    displayedHints?: string;
    displayDecodedHints: boolean;
    onToggleDisplayMode: () => void | Promise<void>;
}

export const GeocacheHintsSection: React.FC<GeocacheHintsSectionProps> = ({
    displayedHints,
    displayDecodedHints,
    onToggleDisplayMode,
    collapsed,
    onSectionCollapsedChange
}) => {
    if (!displayedHints) {
        return undefined;
    }

    return (
        <GeocacheSection
            title='Indices'
            sectionId='hints'
            collapsed={collapsed}
            onSectionCollapsedChange={onSectionCollapsedChange}
            actions={
                <button
                    className='theia-button secondary'
                    onClick={() => { void onToggleDisplayMode(); }}
                    title={displayDecodedHints ? 'Coder (ROT13)' : 'Décoder (ROT13)'}
                >
                    {displayDecodedHints ? 'Coder' : 'Décoder'}
                </button>
            }
        >
            <div style={{ whiteSpace: 'pre-wrap', opacity: 0.9 }}>{displayedHints}</div>
        </GeocacheSection>
    );
};

type CheckerLinkOpenMode = 'same-group' | 'new-group' | 'external-window';

interface GeocacheCheckersSectionProps extends CollapsibleSectionProps {
    checkers?: GeocacheChecker[];
    linkOpenMode?: CheckerLinkOpenMode;
    onOpenUrl?: (url: string, mode: CheckerLinkOpenMode) => void;
    /** Ajoute nom+URL du vérificateur au brouillon du carnet. */
    onAddToNotebook?: (excerpt: string) => void;
    contextMenu?: { x: number; y: number; url: string } | null;
    onShowContextMenu?: (x: number, y: number, url: string) => void;
    onCloseContextMenu?: () => void;
}

/** URL absolue http(s) sûre uniquement — le reste n'est pas navigable. */
function checkerUrl(url?: string): { url: string; host: string } | undefined {
    if (!url) {
        return undefined;
    }
    try {
        const parsed = new URL(url);
        if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') {
            return undefined;
        }
        return { url, host: parsed.hostname.toLowerCase() };
    } catch {
        return undefined;
    }
}

/** GeoCheck seul a un captcha incompatible avec le mini-navigateur. */
function isGeocheckHost(host: string): boolean {
    return host === 'geocheck.org' || host.endsWith('.geocheck.org');
}

export const GeocacheCheckersSection: React.FC<GeocacheCheckersSectionProps> = ({
    checkers,
    linkOpenMode = 'same-group',
    onOpenUrl,
    onAddToNotebook,
    contextMenu,
    onShowContextMenu,
    onCloseContextMenu,
    collapsed,
    onSectionCollapsedChange
}) => {
    // Véridique : coche sur succès, croix sur échec — jamais les deux.
    const [copyState, setCopyState] = React.useState<{ url: string; ok: boolean } | null>(null);
    const copyTimerRef = React.useRef<number | undefined>(undefined);
    React.useEffect(() => () => window.clearTimeout(copyTimerRef.current), []);
    if (!checkers || checkers.length === 0) {
        return undefined;
    }

    const handleClick = (e: React.MouseEvent, url: string): void => {
        e.preventDefault();
        e.stopPropagation();
        if (onOpenUrl) {
            onOpenUrl(url, linkOpenMode);
        } else {
            window.open(url, '_blank');
        }
    };

    const handleContextMenu = (e: React.MouseEvent, url: string): void => {
        e.preventDefault();
        e.stopPropagation();
        if (onShowContextMenu) {
            onShowContextMenu(e.clientX, e.clientY, url);
        }
    };

    // Bouton « Options » : ancré sur le bouton, accessible au clavier.
    const showOptions = (e: React.MouseEvent<HTMLButtonElement>, url: string): void => {
        const rect = e.currentTarget.getBoundingClientRect();
        onShowContextMenu?.(rect.left, rect.bottom + 2, url);
    };

    // L'icône externe ouvre explicitement en fenêtre externe — jamais le mode par défaut.
    const openExternal = (url: string): void => {
        if (onOpenUrl) {
            onOpenUrl(url, 'external-window');
        } else {
            window.open(url, '_blank', 'noopener,noreferrer');
        }
    };

    const copyLink = async (url: string): Promise<void> => {
        try {
            await navigator.clipboard.writeText(url);
            setCopyState({ url, ok: true });
        } catch {
            setCopyState({ url, ok: false });
        }
        window.clearTimeout(copyTimerRef.current);
        copyTimerRef.current = window.setTimeout(() => setCopyState(s => (s?.url === url ? null : s)), 1500);
    };

    const buildContextMenuItems = (url: string): ContextMenuItem[] => [
        {
            label: 'Ouvrir dans un nouvel onglet (même groupe)',
            iconClass: 'codicon codicon-multiple-windows',
            action: () => {
                if (onOpenUrl) { onOpenUrl(url, 'same-group'); } else { window.open(url, '_blank'); }
            }
        },
        {
            label: 'Ouvrir dans un nouveau groupe d\'onglets',
            iconClass: 'codicon codicon-split-horizontal',
            action: () => {
                if (onOpenUrl) { onOpenUrl(url, 'new-group'); } else { window.open(url, '_blank'); }
            }
        },
        {
            label: 'Ouvrir dans une fenêtre externe',
            iconClass: 'codicon codicon-link-external',
            action: () => {
                if (onOpenUrl) { onOpenUrl(url, 'external-window'); } else { window.open(url, '_blank', 'noopener,noreferrer'); }
            }
        }
    ];

    return (
        <GeocacheSection
            title={`Vérificateurs (${checkers.length})`}
            sectionId='checkers'
            collapsed={collapsed}
            onSectionCollapsedChange={onSectionCollapsedChange}
        >
            <ul className='geo-checkers' style={{ margin: 0, padding: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 4, minWidth: 0 }}>
                {checkers.map((checker, index) => {
                    const resolved = checkerUrl(checker.url);
                    return (
                        <li key={checker.id ?? index} className='geo-checkers__row' style={{ display: 'flex', alignItems: 'baseline', gap: 6, flexWrap: 'wrap', minWidth: 0, maxWidth: '100%' }}>
                            {resolved ? (
                                <>
                                    <a
                                        href={resolved.url}
                                        onClick={(e) => handleClick(e, resolved.url)}
                                        onContextMenu={(e) => handleContextMenu(e, resolved.url)}
                                        style={{ cursor: 'pointer', overflowWrap: 'anywhere', minWidth: 0 }}
                                        rel='noreferrer'
                                    >
                                        {checker.name || resolved.host}
                                    </a>
                                    {checker.name ? (
                                        <span style={{ fontSize: '0.8em', color: 'var(--theia-descriptionForeground)', overflowWrap: 'anywhere', minWidth: 0 }}>{resolved.host}</span>
                                    ) : undefined}
                                    <span style={{ display: 'inline-flex', gap: 2, flexWrap: 'wrap', minWidth: 0 }}>
                                        <IconButton
                                            icon='codicon-link-external'
                                            label={`Ouvrir ${checker.name || resolved.host} dans une fenêtre externe`}
                                            onClick={() => openExternal(resolved.url)}
                                        />
                                        <IconButton
                                            icon={copyState?.url === resolved.url ? (copyState.ok ? 'codicon-check' : 'codicon-error') : 'codicon-copy'}
                                            label={`Copier le lien ${checker.name || resolved.host}`}
                                            onClick={() => void copyLink(resolved.url)}
                                        />
                                        <button
                                            type='button'
                                            className='geo-ui-button geo-ui-button--ghost'
                                            title="Options d'ouverture"
                                            aria-label={`Options d'ouverture pour ${checker.name || resolved.host}`}
                                            aria-haspopup='menu'
                                            onClick={(e) => showOptions(e, resolved.url)}
                                        >
                                            <span className='codicon codicon-ellipsis' aria-hidden='true' />
                                        </button>
                                        {onAddToNotebook ? (
                                            <IconButton
                                                icon='codicon-book'
                                                label={`Ajouter ${checker.name || resolved.host} au carnet`}
                                                onClick={() => onAddToNotebook(`Vérificateur : ${checker.name || resolved.host} — ${resolved.url}`)}
                                            />
                                        ) : undefined}
                                    </span>
                                    {copyState?.url === resolved.url ? (
                                        <span role='status' style={{ fontSize: 11, color: 'var(--theia-descriptionForeground)' }}>
                                            {copyState.ok ? 'Copié' : 'Copie impossible'}
                                        </span>
                                    ) : undefined}
                                    {isGeocheckHost(resolved.host) && (
                                        <span
                                            title="GeoCheck utilise un captcha dynamique qui ne s'affiche pas dans le mini-navigateur intégré. Utilisez « Ouvrir dans une fenêtre externe » (clic droit) pour accéder au captcha."
                                            style={{ fontSize: '0.8em', color: 'var(--theia-foreground)', whiteSpace: 'nowrap' }}
                                        >
                                            <span className='codicon codicon-warning' aria-hidden='true' style={{ color: 'var(--theia-warningForeground, #d4a017)' }} /> captcha → fenêtre externe
                                        </span>
                                    )}
                                </>
                            ) : (
                                <span style={{ overflowWrap: 'anywhere' }}>
                                    {checker.name || 'Vérificateur'}
                                    <span style={{ marginLeft: 6, fontSize: '0.8em', color: 'var(--theia-descriptionForeground)', fontStyle: 'italic' }}>Lien indisponible</span>
                                </span>
                            )}
                        </li>
                    );
                })}
            </ul>
            {contextMenu && onCloseContextMenu && (
                <ContextMenu
                    items={buildContextMenuItems(contextMenu.url)}
                    x={contextMenu.x}
                    y={contextMenu.y}
                    onClose={onCloseContextMenu}
                />
            )}
        </GeocacheSection>
    );
};

/** Date ISO au format court FR, ou `undefined` si absente / invalide. */
function formatShortDate(iso?: string): string | undefined {
    if (!iso) {
        return undefined;
    }
    const timestamp = Date.parse(iso);
    if (!Number.isFinite(timestamp)) {
        return undefined;
    }
    return new Date(timestamp).toLocaleDateString('fr-FR');
}

/**
 * Pastille « trouvée / non trouvée » affichée dans l'en-tête. Les deux états sont rendus
 * (et non seulement « trouvée ») pour que le statut soit toujours explicite : une absence
 * de pastille serait ambiguë avec une donnée non chargée.
 */
function renderFoundBadge(geocacheData: GeocacheDto): React.ReactNode {
    const isFound = geocacheData.found === true;
    const foundDate = formatShortDate(geocacheData.found_date);
    const label = isFound
        ? (foundDate ? `Trouvée le ${foundDate}` : 'Trouvée')
        : 'Non trouvée';
    const tooltip = isFound
        ? (foundDate ? `Géocache trouvée le ${foundDate}` : 'Géocache trouvée (date inconnue)')
        : 'Géocache pas encore trouvée';
    const green = 'var(--theia-charts-green, #10b981)';

    return (
        <span
            title={tooltip}
            aria-label={tooltip}
            style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 4,
                borderRadius: 12,
                padding: '2px 10px',
                fontSize: 12,
                fontWeight: 'bold',
                border: `1px solid ${isFound ? green : 'var(--theia-panel-border)'}`,
                background: isFound ? green : 'transparent',
                color: isFound ? 'var(--theia-editor-background)' : 'var(--theia-descriptionForeground, var(--theia-foreground))',
                opacity: isFound ? 1 : 0.85,
            }}
        >
            <span className={isFound ? 'codicon codicon-check' : 'codicon codicon-circle-outline'} style={{ fontSize: 13 }} aria-hidden='true' />
            <span>{label}</span>
        </span>
    );
}

function renderStars(rating?: number, color: string = 'gold'): React.ReactNode {
    if (!rating) {
        return <span>—</span>;
    }

    const fullStars = Math.floor(rating);
    const hasHalfStar = rating % 1 >= 0.5;
    const emptyStars = 5 - fullStars - (hasHalfStar ? 1 : 0);

    const valueLabel = rating.toLocaleString('fr-FR');
    const star = (iconName: string, key: string, opacity?: number): React.ReactNode => (
        <span key={key} className={`codicon codicon-${iconName}`} style={{ color, opacity }} aria-hidden='true' />
    );

    return (
        <span
            style={{ display: 'inline-flex', alignItems: 'center', gap: 1 }}
            title={`${valueLabel} sur 5`}
            aria-label={`${valueLabel} sur 5`}
        >
            {Array.from({ length: fullStars }, (_, i) => star('star-full', `full-${i}`))}
            {hasHalfStar ? star('star-half', 'half') : undefined}
            {Array.from({ length: Math.max(emptyStars, 0) }, (_, i) => star('star-empty', `empty-${i}`, 0.35))}
            <span style={{ marginLeft: 6, fontSize: 12, opacity: 0.7 }} aria-hidden='true'>{valueLabel}</span>
        </span>
    );
}

function renderAttributes(attributes?: GeocacheAttribute[]): React.ReactNode {
    if (!attributes || attributes.length === 0) {
        return undefined;
    }

    return (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {attributes.map((attribute, index) => {
                const iconUrl = getAttributeIconUrlFromAttribute(attribute);
                const tooltipText = `${attribute.is_negative ? 'No ' : ''}${attribute.name}`;

                if (!iconUrl) {
                    return (
                        <span
                            key={index}
                            style={{
                                border: '1px solid var(--theia-foreground)',
                                borderRadius: 4,
                                padding: '2px 6px',
                                fontSize: 12,
                                opacity: attribute.is_negative ? 0.7 : 1
                            }}
                            title={tooltipText}
                        >
                            {attribute.is_negative ? 'No ' : ''}{attribute.name}
                        </span>
                    );
                }

                return (
                    <img
                        key={index}
                        src={iconUrl}
                        alt={tooltipText}
                        title={tooltipText}
                        style={{
                            width: 24,
                            height: 24,
                            opacity: attribute.is_negative ? 0.7 : 1,
                            cursor: 'help'
                        }}
                    />
                );
            })}
        </div>
    );
}

function getAttributeIconUrlFromAttribute(attribute: GeocacheAttribute): string | undefined {
    const iconFilename = attribute.base_filename || `${attribute.name.toLowerCase().replace(/\s+/g, '')}-${attribute.is_negative ? 'no' : 'yes'}`;
    return getAttributeIconUrl(iconFilename);
}

function getArchiveTooltip(status: ArchiveStatus, updatedAt?: string): string {
    if (status === 'synced') {
        return `Archive à jour${updatedAt ? ` (${new Date(updatedAt).toLocaleString()})` : ''}`;
    }
    if (status === 'loading') {
        return 'Synchronisation en cours...';
    }
    return 'Archive non synchronisée';
}
