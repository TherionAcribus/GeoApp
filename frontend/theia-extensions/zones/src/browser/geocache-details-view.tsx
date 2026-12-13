import * as React from 'react';
import { CoordinatesEditor } from './geocache-coordinates-editor';
import { DescriptionEditor } from './geocache-description-editor';
import {
    GeocacheCheckersSection,
    GeocacheDetailsHeader,
    GeocacheHintsSection,
    GeocacheOverviewSection
} from './geocache-details-sections';
import { GeocacheDto } from './geocache-details-types';
import { GeocacheNotePreview } from './geocache-note-preview';
import { GeocacheNotesApiResponse } from './geocache-notes-types';
import { GeocacheFriendFindsBanner } from './geocache-friend-finds-banner';
import { GeocacheTrackablesSection } from './geocache-trackables-section';
import { GeocacheImagesPanel } from './geocache-images-panel';
import { WaypointsEditorWrapper } from './geocache-waypoints-editor';
import { EmptyState, LoadingState } from './state-views';

type GeocacheDetailsHeaderProps = React.ComponentProps<typeof GeocacheDetailsHeader>;
type CoordinatesEditorProps = React.ComponentProps<typeof CoordinatesEditor>;
type DescriptionEditorProps = React.ComponentProps<typeof DescriptionEditor>;
type GeocacheImagesPanelProps = React.ComponentProps<typeof GeocacheImagesPanel>;
type WaypointsEditorProps = React.ComponentProps<typeof WaypointsEditorWrapper>;

/*
 * Versions mémorisées des composants feuilles coûteux. Le widget Theia (ReactWidget)
 * re-rend tout l'arbre a chaque `update()` (ouverture de menu, etc.). Tant que les props
 * passees ici gardent des references stables (cf. geocache-details-widget), `React.memo`
 * evite de re-rendre la galerie d'images, l'editeur de description et les waypoints.
 */
const MemoGeocacheDetailsHeader = React.memo(GeocacheDetailsHeader);
const MemoCoordinatesEditor = React.memo(CoordinatesEditor);
const MemoDescriptionEditor = React.memo(DescriptionEditor);
const MemoGeocacheImagesPanel = React.memo(GeocacheImagesPanel);
const MemoWaypointsEditorWrapper = React.memo(WaypointsEditorWrapper);

interface SectionNavigationProps {
    hasHints: boolean;
    hasImages: boolean;
    hasCheckers: boolean;
    hasTrackables: boolean;
}

/**
 * Sommaire de la fiche : raccourcis directs (large) + <select> complet, plus la
 * section courante mise en évidence. État et observateur sont isolés ici pour
 * que le suivi du défilement ne re-rende pas la fiche entière.
 */
const SectionNavigation: React.FC<SectionNavigationProps> = ({
    hasHints, hasImages, hasCheckers, hasTrackables
}) => {
    const [activeKey, setActiveKey] = React.useState<string>('top');
    const hostRef = React.useRef<HTMLDivElement>(null);

    const entries: [string, string][] = [
        ['top', 'Haut de fiche'],
        ['coordinates', 'Coordonnées'],
        ['stats', 'Statistiques'],
        ['description', 'Description'],
    ];
    if (hasHints) {
        entries.push(['hints', 'Indices']);
    }
    if (hasImages) {
        entries.push(['images', 'Galerie']);
    }
    entries.push(['waypoints', 'Waypoints']);
    if (hasCheckers) {
        entries.push(['checkers', 'Vérificateurs']);
    }
    if (hasTrackables) {
        entries.push(['trackables', 'Trackables']);
    }

    const jump = (element: HTMLElement, key: string): void => {
        const host = element.closest('.geoapp-gcd-sheet');
        const target = host?.querySelector<HTMLElement>(`[data-gcd-target='${key}']`);
        if (!target) {
            return;
        }
        const toggle = target.querySelector<HTMLButtonElement>('.geoapp-gcd-section__toggle');
        if (toggle?.getAttribute('aria-expanded') === 'false' && !toggle.disabled) {
            toggle.click();
        }
        // Le saut est une intention explicite : la section demandée devient
        // l'entrée courante même quand le scroll est clampé près du bas.
        setActiveKey(key);
        requestAnimationFrame(() => {
            (toggle ?? target).focus({ preventScroll: true });
            target.scrollIntoView({ block: 'start', behavior: 'instant' as ScrollBehavior });
        });
    };

    // Section courante = dernier titre visible déjà passé sous la barre sticky.
    // Écoute passive en capture limitée aux scrolls qui contiennent cette fiche ;
    // ResizeObserver sur la barre et la fiche pour les changements de layout.
    React.useEffect(() => {
        const host = hostRef.current;
        const bar = host?.closest<HTMLElement>('.geoapp-gcd-toolbar-sticky');
        const sheet = host?.closest<HTMLElement>('.geoapp-gcd-sheet');
        if (!host || !bar || !sheet) {
            return;
        }
        let raf = 0;
        const measure = (): void => {
            raf = 0;
            if (sheet.offsetHeight === 0 || !host.isConnected) {
                return;
            }
            // Panneau étroit : les raccourcis sont masqués, l'état courant
            // n'a plus de représentation visible.
            const link = host.querySelector<HTMLElement>('.geoapp-gcd-nav__link');
            if (link && getComputedStyle(link).display === 'none') {
                return;
            }
            const threshold = bar.getBoundingClientRect().bottom + 16;
            let last = 'top';
            for (const el of Array.from(sheet.querySelectorAll<HTMLElement>('[data-gcd-target]'))) {
                if (el.getClientRects().length && el.getBoundingClientRect().top < threshold) {
                    last = el.dataset.gcdTarget ?? last;
                }
            }
            setActiveKey(last);
        };
        const onScroll = (event: Event): void => {
            if (event.target instanceof Element && !event.target.contains(host)) {
                return;
            }
            if (!raf) {
                raf = requestAnimationFrame(measure);
            }
        };
        document.addEventListener('scroll', onScroll, { capture: true, passive: true });
        const schedule = (): void => {
            if (!raf) {
                raf = requestAnimationFrame(measure);
            }
        };
        const resizeObserver = typeof ResizeObserver !== 'undefined'
            ? new ResizeObserver(schedule)
            : undefined;
        resizeObserver?.observe(bar);
        resizeObserver?.observe(sheet);
        measure();
        return () => {
            document.removeEventListener('scroll', onScroll, { capture: true });
            resizeObserver?.disconnect();
            if (raf) {
                cancelAnimationFrame(raf);
            }
        };
    }, [hasHints, hasImages, hasCheckers, hasTrackables]);

    const quick: [string, string, string][] = [
        ['description', 'codicon-file-text', 'Description'],
    ];
    if (hasImages) {
        quick.push(['images', 'codicon-file-media', 'Galerie']);
    }
    quick.push(['waypoints', 'codicon-location', 'Waypoints']);

    return (
        <div className='geoapp-gcd-nav' role='group' aria-label='Accès direct aux sections' ref={hostRef}>
            {quick.map(([key, icon, label]) => (
                <button
                    key={key}
                    type='button'
                    className={`theia-button secondary geoapp-gcd-nav__link${activeKey === key ? ' is-current' : ''}`}
                    aria-label={`Aller à ${label}`}
                    aria-current={activeKey === key ? 'location' : undefined}
                    title={`Aller à ${label}`}
                    onClick={e => jump(e.currentTarget, key)}
                >
                    <span className={`codicon ${icon}`} aria-hidden='true' />
                    <span className='geoapp-gcd-nav__text'>{label}</span>
                </button>
            ))}
            <select
                className='geo-ui-field geoapp-gcd-jump'
                aria-label='Aller à une section de la fiche'
                value=''
                onChange={e => jump(e.currentTarget, e.target.value)}
            >
                <option value='' disabled>Sommaire</option>
                {entries.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
        </div>
    );
};

interface GeocacheDetailsViewProps {
    isLoading: boolean;
    geocacheData?: GeocacheDto;
    headerProps: GeocacheDetailsHeaderProps;
    coordinatesEditorProps: CoordinatesEditorProps;
    descriptionEditorProps: DescriptionEditorProps;
    displayedHints?: string;
    displayDecodedHints: boolean;
    onToggleHintsDisplayMode: () => void | Promise<void>;
    imagesPanelProps?: GeocacheImagesPanelProps;
    waypointsEditorProps: WaypointsEditorProps;
    onRefresh?: () => void | Promise<void>;
    /** Rafraîchissement en cours : anime l'icône du bouton de rafraîchissement de l'en-tête. */
    isRefreshing?: boolean;
    logsSummaryEntries?: import('./geocache-logs-summary').LogSummaryEntry[];
    logsSummaryTotalCount?: number;
    isLogsSummaryLoading?: boolean;
    onOpenLogs?: () => void;
    /** Nombre de notes GeoApp (extra `notes_count`), pour l'aperçu dépliable. */
    notesCount?: number;
    /** Chargement lazy du contenu des notes au premier dépliage de l'aperçu. */
    onFetchNotes?: () => Promise<GeocacheNotesApiResponse>;
    onOpenNotes?: () => void;
    checkerLinkOpenMode?: 'same-group' | 'new-group' | 'external-window';
    onOpenCheckerUrl?: (url: string, mode: 'same-group' | 'new-group' | 'external-window') => void;
    /** Ajoute nom+URL d'un vérificateur au brouillon du carnet. */
    onAddCheckerToNotebook?: (excerpt: string) => void;
    checkerContextMenu?: { x: number; y: number; url: string } | null;
    onShowCheckerContextMenu?: (x: number, y: number, url: string) => void;
    onCloseCheckerContextMenu?: () => void;
    /** URL du backend, pour le bandeau « amis ayant trouvé » (masqué si absente). */
    apiBaseUrl?: string;
    /** Ids des sections repliées (persisté en préférence). */
    collapsedSections?: ReadonlySet<string>;
    onSectionCollapsedChange?: (sectionId: string, collapsed: boolean) => void;
}

export const GeocacheDetailsView: React.FC<GeocacheDetailsViewProps> = ({
    isLoading,
    geocacheData,
    headerProps,
    coordinatesEditorProps,
    descriptionEditorProps,
    displayedHints,
    displayDecodedHints,
    onToggleHintsDisplayMode,
    imagesPanelProps,
    waypointsEditorProps,
    onRefresh,
    isRefreshing,
    logsSummaryEntries,
    logsSummaryTotalCount,
    isLogsSummaryLoading,
    onOpenLogs,
    notesCount,
    onFetchNotes,
    onOpenNotes,
    checkerLinkOpenMode,
    onOpenCheckerUrl,
    onAddCheckerToNotebook,
    checkerContextMenu,
    onShowCheckerContextMenu,
    onCloseCheckerContextMenu,
    apiBaseUrl,
    collapsedSections,
    onSectionCollapsedChange
}) => {
    /*
     * Sommaire de la fiche : stable tant que la présence des sections ne change
     * pas — les dépendances sont des booléens, pas les objets de props.
     */
    const sectionNav = React.useMemo(() => (
        <SectionNavigation
            hasHints={Boolean(displayedHints)}
            hasImages={Boolean(imagesPanelProps)}
            hasCheckers={Boolean(geocacheData?.checkers?.length)}
            hasTrackables={Boolean(apiBaseUrl && geocacheData?.id)}
        />
    ), [Boolean(displayedHints), Boolean(imagesPanelProps),
        Boolean(geocacheData?.checkers?.length), Boolean(apiBaseUrl), Boolean(geocacheData?.id)]);

    // Hauteur réelle de la barre sticky -> --gcd-toolbar-height pour scroll-margin.
    const sheetRef = React.useRef<HTMLDivElement>(null);
    React.useEffect(() => {
        const sheet = sheetRef.current;
        const toolbar = sheet?.querySelector<HTMLElement>('.geoapp-gcd-toolbar-sticky');
        if (!sheet || !toolbar || typeof ResizeObserver === 'undefined') {
            return;
        }
        const update = (): void => sheet.style.setProperty('--gcd-toolbar-height', `${toolbar.offsetHeight}px`);
        update();
        const observer = new ResizeObserver(update);
        observer.observe(toolbar);
        return () => observer.disconnect();
    }, [geocacheData]);

    return (
    <div className='geoapp-gcd-sheet p-2' style={{ position: 'relative' }} ref={sheetRef}>
        {/* Premier chargement uniquement : aucune donnée à afficher encore */}
        {isLoading && !geocacheData ? <LoadingState /> : undefined}
        {!isLoading && !geocacheData ? (
            <EmptyState icon='fa-map-marker' title='Aucune géocache sélectionnée' description='Sélectionnez une géocache pour afficher ses détails.' />
        ) : undefined}
        {/* flex et pas grid : le containing block sticky d'un item de grid est sa
            grid area (sa propre ligne), tandis que celui d'un item flex est le
            content-box du conteneur. La colonne flex permet donc à la barre
            d'outils de rester collée sur toute la hauteur de la fiche. */}
        {geocacheData ? (
            <div
                className='geoapp-gcd-content'
                style={{
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 10,
                    // Rechargement avec données existantes : on garde le contenu visible mais on
                    // signale discrètement la mise à jour et on neutralise les interactions.
                    opacity: isLoading ? 0.6 : 1,
                    pointerEvents: isLoading ? 'none' : undefined
                }}
                aria-busy={isLoading}
            >
                <MemoGeocacheDetailsHeader {...headerProps} navigation={sectionNav} onRefresh={onRefresh} isRefreshing={isRefreshing} />

                {geocacheData.id && onFetchNotes && onOpenNotes ? (
                    <GeocacheNotePreview
                        geocacheId={geocacheData.id}
                        notesCount={notesCount ?? geocacheData.notes_count}
                        hasPersonalNote={geocacheData.has_personal_note}
                        fetchNotes={onFetchNotes}
                        onOpenNotes={onOpenNotes}
                    />
                ) : undefined}

                {apiBaseUrl && geocacheData.id ? (
                    <GeocacheFriendFindsBanner geocacheId={geocacheData.id} apiBaseUrl={apiBaseUrl} />
                ) : undefined}

                <GeocacheOverviewSection
                    geocacheData={geocacheData}
                    coordinatesEditor={<MemoCoordinatesEditor key={geocacheData.id} {...coordinatesEditorProps} />}
                    logsSummaryEntries={logsSummaryEntries}
                    logsSummaryTotalCount={logsSummaryTotalCount}
                    isLogsSummaryLoading={isLogsSummaryLoading}
                    onOpenLogs={onOpenLogs}
                />

                <MemoDescriptionEditor
                    {...descriptionEditorProps}
                    collapsed={collapsedSections?.has('description')}
                    onSectionCollapsedChange={onSectionCollapsedChange}
                />

                <GeocacheHintsSection
                    displayedHints={displayedHints}
                    displayDecodedHints={displayDecodedHints}
                    onToggleDisplayMode={onToggleHintsDisplayMode}
                    collapsed={collapsedSections?.has('hints')}
                    onSectionCollapsedChange={onSectionCollapsedChange}
                />

                {imagesPanelProps ? (
                    <MemoGeocacheImagesPanel
                        key={imagesPanelProps.geocacheId}
                        {...imagesPanelProps}
                        collapsed={collapsedSections?.has('images')}
                        onSectionCollapsedChange={onSectionCollapsedChange}
                    />
                ) : undefined}

                <MemoWaypointsEditorWrapper
                    key={geocacheData?.id}
                    {...waypointsEditorProps}
                    collapsed={collapsedSections?.has('waypoints')}
                    onSectionCollapsedChange={onSectionCollapsedChange}
                />

                <GeocacheCheckersSection
                    checkers={geocacheData.checkers}
                    linkOpenMode={checkerLinkOpenMode}
                    onOpenUrl={onOpenCheckerUrl}
                    onAddToNotebook={onAddCheckerToNotebook}
                    contextMenu={checkerContextMenu}
                    onShowContextMenu={onShowCheckerContextMenu}
                    onCloseContextMenu={onCloseCheckerContextMenu}
                    collapsed={collapsedSections?.has('checkers')}
                    onSectionCollapsedChange={onSectionCollapsedChange}
                />

                {apiBaseUrl && geocacheData.gc_code ? (
                    <GeocacheTrackablesSection
                        gcCode={geocacheData.gc_code}
                        apiBaseUrl={apiBaseUrl}
                        card
                        collapsed={collapsedSections?.has('trackables')}
                        onSectionCollapsedChange={onSectionCollapsedChange}
                    />
                ) : undefined}
            </div>
        ) : undefined}
        {/* Indicateur discret de rechargement, superpose sans demonter le contenu */}
        {isLoading && geocacheData ? (
            <div
                style={{
                    position: 'absolute',
                    top: 8,
                    right: 8,
                    display: 'flex',
                    alignItems: 'center',
                    gap: 6,
                    padding: '4px 10px',
                    fontSize: 12,
                    borderRadius: 12,
                    background: 'var(--theia-editor-background)',
                    border: '1px solid var(--theia-panel-border)',
                    boxShadow: '0 2px 6px rgba(0, 0, 0, 0.25)',
                    zIndex: 10,
                    pointerEvents: 'none'
                }}
            >
                <span className='codicon codicon-loading codicon-modifier-spin' style={{ fontSize: 12 }} aria-hidden='true' />
                <span>Mise à jour…</span>
            </div>
        ) : undefined}
    </div>
);
};
