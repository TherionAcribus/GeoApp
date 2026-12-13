import * as React from 'react';
import DOMPurify from '@theia/core/shared/dompurify';
import { Button, IconButton, SearchInput } from 'geoapp-ui';
import { DescriptionAnalysis } from './description-analysis';
import { DescriptionSelection, SelectionAction } from './description-selection';
import { useDescriptionFind } from './use-description-find';
import '../../src/browser/style/description-reader.css';

type Mode = 'original' | 'reading' | 'analysis';

const MODES: { id: Mode; label: string; icon: string; title: string }[] = [
    { id: 'original', label: 'Original', icon: 'file', title: 'Mise en forme telle que publiée' },
    { id: 'reading', label: 'Lecture', icon: 'book', title: 'Typographie uniforme pour une lecture confortable' },
    { id: 'analysis', label: 'Analyse', icon: 'search', title: 'Repérer les indices cachés dans le code de la description' }
];

const MIN_ZOOM = 80;
const MAX_ZOOM = 180;
const ZOOM_STEP = 10;

const Listing = React.memo(function Listing({ html }: { html: string }): React.ReactElement {
    return <div className='geo-desc__listing' dangerouslySetInnerHTML={{ __html: html }} />;
});

export interface DescriptionReaderProps {
    html: string;
    busy?: boolean;
    onOpenExternalUrl?: (url: string) => void;
    /** Actions contextuelles sur la sélection texte (résolution de Mystery). */
    onSelectionAction?: (action: SelectionAction, text: string) => void | Promise<void>;
}

export const DescriptionReader: React.FC<DescriptionReaderProps> = ({ html, busy, onOpenExternalUrl, onSelectionAction }) => {
    const [mode, setMode] = React.useState<Mode>('original');
    const [zoom, setZoom] = React.useState(100);
    const [findOpen, setFindOpen] = React.useState(false);
    const [query, setQuery] = React.useState('');
    const [expanded, setExpanded] = React.useState(false);
    const [status, setStatus] = React.useState('');

    const listingWrapRef = React.useRef<HTMLDivElement>(null);
    const dialogRef = React.useRef<HTMLDialogElement>(null);
    const findTriggerRef = React.useRef<HTMLButtonElement>(null);
    const expandBtnRef = React.useRef<HTMLButtonElement>(null);
    const statusTimer = React.useRef<number | undefined>(undefined);

    // Le HTML provient de geocaching.com : nettoyé avant injection. Mémoïsé tant que html ne change pas.
    const sanitizedHtml = React.useMemo(() => DOMPurify.sanitize(html), [html]);

    const find = useDescriptionFind(listingWrapRef, query, findOpen, mode, expanded, sanitizedHtml);

    const showStatus = React.useCallback((message: string) => {
        setStatus(message);
        window.clearTimeout(statusTimer.current);
        statusTimer.current = window.setTimeout(() => setStatus(''), 4000);
    }, []);

    React.useEffect(() => {
        setStatus('');
        return () => window.clearTimeout(statusTimer.current);
    }, [html, mode]);

    const handleListingClick = React.useCallback((e: React.MouseEvent) => {
        const link = (e.target as HTMLElement).closest('a');
        if (!link) { return; }
        e.preventDefault();
        e.stopPropagation();
        const href = link.getAttribute('href');
        if (!href?.trim()) { return; }
        let url: URL;
        try {
            url = new URL(href, document.baseURI);
        } catch {
            return;
        }
        if (url.protocol !== 'http:' && url.protocol !== 'https:') { return; }
        const resolved = url.href;
        if (onOpenExternalUrl) {
            onOpenExternalUrl(resolved);
        } else {
            window.open(resolved, '_blank', 'noopener,noreferrer');
        }
    }, [onOpenExternalUrl]);

    const copyText = React.useCallback(async () => {
        const text = listingWrapRef.current?.innerText ?? '';
        if (!text.trim()) {
            showStatus('Rien à copier.');
            return;
        }
        try {
            await navigator.clipboard.writeText(text);
            showStatus('Texte de la description copié.');
        } catch {
            showStatus('La copie a échoué.');
        }
    }, [showStatus]);

    const suppressFocusRestore = React.useRef(false);
    const closeDialog = React.useCallback(() => {
        setExpanded(false);
        // Le bouton d'agrandissement est démonté tant que la boîte est ouverte :
        // on attend le re-rendu pour lui rendre le focus (sauf handoff externe).
        requestAnimationFrame(() => {
            if (!suppressFocusRestore.current) {
                expandBtnRef.current?.focus({ preventScroll: true });
            }
            suppressFocusRestore.current = false;
        });
    }, []);

    // Les actions de sélection ouvrent des vues externes : la boîte se ferme
    // d'abord, sans voler le focus vers le bouton d'agrandissement.
    const handleSelectionAction = React.useCallback(async (action: SelectionAction, text: string) => {
        if (expanded) {
            suppressFocusRestore.current = true;
            dialogRef.current?.close();
            setExpanded(false);
        }
        await onSelectionAction?.(action, text);
    }, [expanded, onSelectionAction]);

    React.useLayoutEffect(() => {
        const dlg = dialogRef.current;
        if (expanded && dlg && !dlg.open) {
            try { dlg.showModal(); } catch { /* déjà ouverte */ }
        }
    }, [expanded]);

    const closeFind = React.useCallback(() => {
        setFindOpen(false);
        setQuery('');
        findTriggerRef.current?.focus({ preventScroll: true });
    }, []);

    const handleDialogCancel = React.useCallback((e: React.SyntheticEvent) => {
        // Échap ferme d'abord la recherche, puis la boîte.
        if (findOpen) {
            e.preventDefault();
            setFindOpen(false);
            setQuery('');
            findTriggerRef.current?.focus({ preventScroll: true });
        }
    }, [findOpen]);

    const body = (
        <div className='geo-desc__controls'>
            <div className='geo-desc__toolbar'>
                <div className='geo-desc__modes' role='group' aria-label='Mode de consultation'>
                    {MODES.map(m => (
                        <Button
                            key={m.id}
                            variant='ghost'
                            className={`geo-desc__mode-btn${mode === m.id ? ' geo-desc__mode-btn--active' : ''}`}
                            aria-pressed={mode === m.id}
                            title={m.title}
                            onClick={() => setMode(m.id)}
                        >
                            <span className={`codicon codicon-${m.icon}`} aria-hidden='true' /> {m.label}
                        </Button>
                    ))}
                </div>
                <div className='geo-desc__tools' role='group' aria-label='Outils de lecture'>
                    <IconButton icon='codicon-zoom-out' label='Réduire le texte'
                        disabled={zoom - ZOOM_STEP < MIN_ZOOM} onClick={() => setZoom(z => Math.max(MIN_ZOOM, z - ZOOM_STEP))} />
                    <button type='button' className='geo-desc__zoom-reset' title='Réinitialiser la taille du texte'
                        onClick={() => setZoom(100)}>{zoom} %</button>
                    <IconButton icon='codicon-zoom-in' label='Agrandir le texte'
                        disabled={zoom + ZOOM_STEP > MAX_ZOOM} onClick={() => setZoom(z => Math.min(MAX_ZOOM, z + ZOOM_STEP))} />
                    <span className='geo-desc__sep' aria-hidden='true' />
                    <button ref={findTriggerRef} type='button' className={`geo-desc__icon-btn${findOpen ? ' geo-desc__icon-btn--active' : ''}`}
                        aria-label='Rechercher dans la description' title='Rechercher dans la description'
                        aria-pressed={findOpen}
                        onClick={() => (findOpen ? closeFind() : setFindOpen(true))}>
                        <span className='codicon codicon-search' aria-hidden='true' />
                    </button>
                    <IconButton icon='codicon-copy' label='Copier le texte de la description' onClick={copyText} />
                    <button ref={expandBtnRef} type='button' className='geo-desc__icon-btn'
                        aria-label={expanded ? 'Réduire la description' : 'Agrandir la description'}
                        title={expanded ? 'Réduire la description' : 'Agrandir la description'}
                        autoFocus={expanded}
                        onClick={() => {
                            if (expanded) {
                                closeDialog();
                            } else {
                                suppressFocusRestore.current = false;
                                setExpanded(true);
                            }
                        }}>
                        <span className={`codicon codicon-${expanded ? 'screen-normal' : 'screen-full'}`} aria-hidden='true' />
                    </button>
                </div>
            </div>
            {findOpen ? (
                <div className='geo-desc__find'>
                    <SearchInput
                        label='Rechercher dans la description'
                        placeholder='Rechercher dans la description'
                        value={query}
                        autoFocus
                        onChange={e => setQuery(e.target.value)}
                        onKeyDown={e => {
                            if (e.key === 'Enter') {
                                e.preventDefault();
                                find.stepMatch(e.shiftKey ? -1 : 1);
                            } else if (e.key === 'Escape') {
                                e.preventDefault();
                                e.stopPropagation();
                                closeFind();
                            }
                        }}
                    />
                    <span className='geo-desc__find-count' aria-live='polite'>
                        {query.trim()
                            ? (find.matchCount
                                ? `${find.matchIndex + 1}/${find.capped ? '500+' : find.matchCount}`
                                : '0 résultat')
                            : ''}
                    </span>
                    <IconButton icon='codicon-arrow-up' label='Occurrence précédente'
                        disabled={!find.matchCount} onClick={() => find.stepMatch(-1)} />
                    <IconButton icon='codicon-arrow-down' label='Occurrence suivante'
                        disabled={!find.matchCount} onClick={() => find.stepMatch(1)} />
                    <IconButton icon='codicon-close' label='Fermer la recherche' onClick={closeFind} />
                </div>
            ) : undefined}
            {status ? <div className='geo-desc__status' role='status'>{status}</div> : undefined}
        </div>
    );

    const listing = (
        <>
            {/* L'analyse porte sur le HTML brut injecté dans un <template> inerte :
                DOMPurify supprime les commentaires, qui sont justement des indices. */}
            {mode === 'analysis' ? <DescriptionAnalysis html={html} /> : undefined}
            {onSelectionAction && !busy && !findOpen ? (
                <DescriptionSelection
                    key={`${mode}|${expanded}`}
                    surface={listingWrapRef}
                    source={html}
                    onAction={handleSelectionAction}
                />
            ) : undefined}
            <div className='geo-desc__content' style={{ zoom: zoom / 100 } as React.CSSProperties}>
                <div ref={listingWrapRef} className='geo-desc__surface' tabIndex={-1} onClick={handleListingClick}>
                    <Listing html={sanitizedHtml} />
                </div>
            </div>
        </>
    );

    if (!html.trim()) {
        return (
            <div className='geo-desc geo-desc--mode-original'>
                <p className='geo-desc__empty'>Aucune description disponible.</p>
            </div>
        );
    }

    return (
        <div className={`geo-desc geo-desc--mode-${mode}`} aria-busy={busy || undefined}>
            {expanded ? (
                <dialog
                    ref={dialogRef}
                    className='geo-desc__dialog'
                    aria-label='Description agrandie'
                    onClose={closeDialog}
                    onCancel={handleDialogCancel}
                >
                    <div className={`geo-desc geo-desc--mode-${mode} geo-desc--dialog`}>
                        {body}
                        {listing}
                    </div>
                </dialog>
            ) : (
                <>
                    {body}
                    {listing}
                </>
            )}
        </div>
    );
};
