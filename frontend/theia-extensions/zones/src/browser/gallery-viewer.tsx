import * as React from 'react';
import type { GeocacheImageV2Dto } from './geocache-images-panel';
import { comparisonPairs } from './gallery-images';
import '../../src/browser/style/gallery-viewer.css';

export interface GalleryViewerProps {
    /** Image affichée (doit rester dans `images` pour naviguer). */
    image: GeocacheImageV2Dto;
    /** Liste de navigation : les images filtrées de la grille. */
    images: GeocacheImageV2Dto[];
    /** Toutes les images visibles (domaines) : relations original↔dérivées. */
    available: GeocacheImageV2Dto[];
    resolveImageUrl: (url: string) => string;
    isMissing: (img: GeocacheImageV2Dto | null | undefined) => boolean;
    titleOf: (img: GeocacheImageV2Dto) => string;
    formatByteSize: (value?: number | null) => string;
    onNavigate: (imageId: number) => void;
    onClose: () => void;
    onEdit: (imageId: number) => void;
    onObserve?: (image: GeocacheImageV2Dto) => void;
    isChatSelected?: (imageId: number) => boolean;
    onToggleChat?: (imageId: number) => void;
}

const ZOOM_MIN = 100;
const ZOOM_MAX = 800;
const ZOOM_STEP = 50;

/** Offset normalisé partagé : -1..1 dans chaque axe, relatif au dépassement
 *  réel de chaque volet (images de tailles différentes = même position
 *  relative). */
interface NormOffset { x: number; y: number }
const ZERO: NormOffset = { x: 0, y: 0 };
const clampNorm = (v: number): number => Math.max(-1, Math.min(1, v));

interface GalleryPaneProps {
    img: GeocacheImageV2Dto;
    src: string;
    label: string;
    missing: boolean;
    zoom: number;
    norm: NormOffset;
    onPanNorm: (norm: NormOffset) => void;
}

/** Volet d'affichage : mesure l'image ajustée, applique l'offset normalisé
 *  selon SES bornes réelles, gère chargement/erreur/réessai lui-même. */
const GalleryPane: React.FC<GalleryPaneProps> = ({ img, src, label, missing, zoom, norm, onPanNorm }) => {
    const stageRef = React.useRef<HTMLDivElement>(null);
    const imgRef = React.useRef<HTMLImageElement>(null);
    const dragRef = React.useRef<{ pointerId: number; startX: number; startY: number; base: NormOffset; maxX: number; maxY: number } | null>(null);
    const [fitted, setFitted] = React.useState({ stageW: 0, stageH: 0, imgW: 0, imgH: 0 });
    const [natural, setNatural] = React.useState<{ w: number; h: number } | undefined>(undefined);
    const [loading, setLoading] = React.useState(Boolean(src));
    const [failed, setFailed] = React.useState(false);
    const [retry, setRetry] = React.useState(0);

    const measure = React.useCallback(() => {
        setFitted({
            stageW: stageRef.current?.clientWidth ?? 0,
            stageH: stageRef.current?.clientHeight ?? 0,
            // offsetWidth/Height ignorent transform : taille « ajustée » réelle.
            imgW: imgRef.current?.offsetWidth ?? 0,
            imgH: imgRef.current?.offsetHeight ?? 0,
        });
    }, []);

    React.useLayoutEffect(() => {
        measure();
        const ro = new ResizeObserver(measure);
        if (stageRef.current) {
            ro.observe(stageRef.current);
        }
        if (imgRef.current) {
            ro.observe(imgRef.current);
        }
        return () => ro.disconnect();
    }, [measure, retry, failed]);

    const scale = zoom / 100;
    const maxX = Math.max(0, (fitted.imgW * scale - fitted.stageW) / 2);
    const maxY = Math.max(0, (fitted.imgH * scale - fitted.stageH) / 2);
    const transform = `translate(${(norm.x * maxX).toFixed(1)}px, ${(norm.y * maxY).toFixed(1)}px) scale(${scale})`;

    const onPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
        // Pas de vol des clics (bouton Réessayer) ni de pan inutile à 100 %.
        if (zoom <= ZOOM_MIN || e.button !== 0 || (e.target as HTMLElement).closest('button')) {
            return;
        }
        dragRef.current = { pointerId: e.pointerId, startX: e.clientX, startY: e.clientY, base: norm, maxX, maxY };
        e.currentTarget.setPointerCapture(e.pointerId);
    };
    const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
        const drag = dragRef.current;
        if (!drag || drag.pointerId !== e.pointerId) {
            return;
        }
        // Delta pixels → normalisé selon les bornes de CE volet.
        const nx = drag.maxX > 0 ? drag.base.x + (e.clientX - drag.startX) / drag.maxX : 0;
        const ny = drag.maxY > 0 ? drag.base.y + (e.clientY - drag.startY) / drag.maxY : 0;
        onPanNorm({ x: clampNorm(nx), y: clampNorm(ny) });
    };
    const endDrag = (e: React.PointerEvent<HTMLDivElement>) => {
        if (dragRef.current?.pointerId === e.pointerId) {
            dragRef.current = null;
        }
    };

    const showImage = !missing && Boolean(src) && !failed;
    return (
        <div
            ref={stageRef}
            className={`geo-viewer__stage${zoom > ZOOM_MIN && showImage ? ' is-pannable' : ''}`}
            role='group'
            aria-label={label}
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={endDrag}
            onPointerCancel={endDrag}
        >
            <span className='geo-viewer__pane-label'>
                {label}{natural ? ` · ${natural.w}×${natural.h}` : ''}
            </span>
            {loading && showImage ? (
                <div className='geo-viewer__loading'>
                    <span className='codicon codicon-loading codicon-modifier-spin' aria-hidden='true' />
                </div>
            ) : undefined}
            {missing || !src ? (
                <div className='geo-viewer__placeholder'>
                    <span className='codicon codicon-warning' aria-hidden='true' />
                </div>
            ) : failed ? (
                <div className='geo-viewer__placeholder'>
                    <span className='codicon codicon-warning' aria-hidden='true' />
                    <strong>Impossible de charger l'image</strong>
                    <button
                        type='button'
                        className='geo-viewer__btn geo-viewer__btn--labelled'
                        onClick={e => { e.stopPropagation(); setFailed(false); setLoading(true); setRetry(r => r + 1); }}
                    >
                        Réessayer
                    </button>
                </div>
            ) : (
                <img
                    key={`${img.id}:${src}:${retry}`}
                    ref={imgRef}
                    src={src}
                    alt={label}
                    draggable={false}
                    style={{ transform }}
                    onLoad={e => {
                        setLoading(false);
                        setNatural({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight });
                        measure();
                    }}
                    onError={() => { setLoading(false); setFailed(true); }}
                />
            )}
        </div>
    );
};

/** Visionneuse plein écran : navigation sur les images filtrées, zoom
 *  100→800 % avec pan normalisé borné, comparaison original↔dérivée. */
export const GalleryViewer: React.FC<GalleryViewerProps> = props => {
    const { image, images } = props;
    const dialogRef = React.useRef<HTMLDialogElement>(null);
    const [zoom, setZoom] = React.useState(ZOOM_MIN);
    const [norm, setNorm] = React.useState<NormOffset>(ZERO);
    const [compareOpen, setCompareOpen] = React.useState(false);
    const [compareId, setCompareId] = React.useState<number | undefined>(undefined);

    const index = images.findIndex(img => img.id === image.id);

    const viewable = React.useCallback(
        (img: GeocacheImageV2Dto | null | undefined): img is GeocacheImageV2Dto => Boolean(img && img.url && !props.isMissing(img)),
        [props.isMissing]
    );
    // Paires éligibles : la chaîne parentale traverse les images manquantes,
    // mais les choix proposés sont uniquement des images affichables.
    const pair = React.useMemo(() => {
        const raw = comparisonPairs(image, props.available);
        if (!raw || !viewable(raw.original)) {
            return undefined;
        }
        const derived = raw.derived.filter(viewable);
        return derived.length ? { original: raw.original, derived } : undefined;
    }, [image, props.available, viewable]);

    // Réinitialisation à chaque navigation : pas de zoom/pan/comparaison
    // hérités d'une image à l'autre.
    React.useEffect(() => {
        setZoom(ZOOM_MIN);
        setNorm(ZERO);
        setCompareOpen(false);
        if (!pair) {
            setCompareId(undefined);
            return;
        }
        // La dérivée courante est la version comparée par défaut ; sinon la
        // première dérivée disponible.
        const currentIsDerived = pair.derived.some(d => d.id === image.id);
        setCompareId(currentIsDerived ? image.id : pair.derived[0].id);
    }, [image.id]); // eslint-disable-line react-hooks/exhaustive-deps

    React.useLayoutEffect(() => {
        const dlg = dialogRef.current!;
        dlg.showModal();
        // close() avant le démontage : le navigateur restitue alors le focus
        // sur l'élément déclencheur (le retrait DOM le laisserait sur body).
        return () => { if (dlg.open) { dlg.close(); } };
    }, []);

    const navigateBy = React.useCallback((delta: number) => {
        if (index < 0 || !images.length) {
            return;
        }
        const next = images[Math.max(0, Math.min(images.length - 1, index + delta))];
        if (next && next.id !== image.id) {
            props.onNavigate(next.id);
        }
    }, [images, index, image.id, props]);

    const navigateTo = React.useCallback((edge: 'first' | 'last') => {
        const target = edge === 'first' ? images[0] : images[images.length - 1];
        if (target && target.id !== image.id) {
            props.onNavigate(target.id);
        }
    }, [images, image.id, props]);

    const zoomBy = React.useCallback((delta: number) => {
        setZoom(z => Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, z + delta)));
    }, []);

    // Retour à l'ajustement (zoom = 100 %) : l'offset se recentre. Effet
    // séparé — jamais de setState dans un updater setState.
    React.useEffect(() => {
        if (zoom === ZOOM_MIN) {
            setNorm(ZERO);
        }
    }, [zoom]);

    // Clavier : flèches/bords/zoom, ignoré avec modifieurs ou depuis un champ.
    // Capture sur window : la visionneuse doit voir Échap même quand un
    // gestionnaire applicatif consomme l'événement au niveau document.
    React.useEffect(() => {
        const onKeyDown = (e: KeyboardEvent) => {
            if (e.key === 'Escape') {
                if (dialogRef.current?.open) {
                    e.preventDefault();
                    e.stopPropagation();
                    props.onClose();
                }
                return;
            }
            if (e.ctrlKey || e.metaKey || e.altKey) {
                return;
            }
            const target = e.target as HTMLElement | null;
            if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT' || target.isContentEditable)) {
                return;
            }
            switch (e.key) {
                case 'ArrowLeft': e.preventDefault(); navigateBy(-1); break;
                case 'ArrowRight': e.preventDefault(); navigateBy(1); break;
                case 'Home': e.preventDefault(); navigateTo('first'); break;
                case 'End': e.preventDefault(); navigateTo('last'); break;
                case '+': case '=': e.preventDefault(); zoomBy(ZOOM_STEP); break;
                case '-': e.preventDefault(); zoomBy(-ZOOM_STEP); break;
                case '0': e.preventDefault(); setZoom(ZOOM_MIN); setNorm(ZERO); break;
            }
        };
        window.addEventListener('keydown', onKeyDown, true);
        return () => window.removeEventListener('keydown', onKeyDown, true);
    }, [navigateBy, navigateTo, zoomBy, props]);

    const missing = props.isMissing(image);
    const title = props.titleOf(image);
    const compareImage = compareOpen && pair ? pair.derived.find(d => d.id === compareId) ?? pair.derived[0] : undefined;
    // En comparaison, les actions et métadonnées visent la dérivée affichée.
    const actionImage = compareImage ?? image;
    const chatSelected = props.isChatSelected?.(actionImage.id) ?? false;

    const paneOf = (img: GeocacheImageV2Dto, label: string) => (
        <GalleryPane
            key={`${img.id}:${img.url ? props.resolveImageUrl(img.url) : 'none'}`}
            img={img}
            src={img.url ? props.resolveImageUrl(img.url) : ''}
            label={label}
            missing={props.isMissing(img)}
            zoom={zoom}
            norm={norm}
            onPanNorm={setNorm}
        />
    );

    return (
        <dialog
            ref={dialogRef}
            className='geo-viewer'
            aria-label={`Visionneuse d'image : ${title}`}
            onCancel={e => { e.preventDefault(); props.onClose(); }}
            onClick={e => { if (e.target === dialogRef.current) { props.onClose(); } }}
        >
            <div className='geo-viewer__frame'>
                <header className='geo-viewer__head'>
                    <span className='geo-viewer__counter' aria-live='polite'>
                        {compareImage
                            ? `Comparaison · ${props.titleOf(actionImage)}`
                            : `${index >= 0 ? `${index + 1} / ${images.length} · ` : ''}${title}`}
                    </span>
                    <div className='geo-viewer__head-actions'>
                        <button type='button' className='geo-viewer__btn' aria-label='Image précédente' title='Image précédente (←)'
                            disabled={index <= 0} onClick={() => navigateBy(-1)}>
                            <span className='codicon codicon-chevron-left' aria-hidden='true' />
                        </button>
                        <button type='button' className='geo-viewer__btn' aria-label='Image suivante' title='Image suivante (→)'
                            disabled={index < 0 || index >= images.length - 1} onClick={() => navigateBy(1)}>
                            <span className='codicon codicon-chevron-right' aria-hidden='true' />
                        </button>
                        <button type='button' className='geo-viewer__btn' aria-label='Fermer la visionneuse' title='Fermer (Échap)'
                            onClick={props.onClose} autoFocus>
                            <span className='codicon codicon-close' aria-hidden='true' />
                        </button>
                    </div>
                </header>

                <div className='geo-viewer__toolbar' role='group' aria-label='Zoom et comparaison'>
                    <button type='button' className='geo-viewer__btn' aria-label='Zoom arrière' title='Zoom arrière (-)'
                        disabled={zoom <= ZOOM_MIN} onClick={() => zoomBy(-ZOOM_STEP)}>
                        <span className='codicon codicon-zoom-out' aria-hidden='true' />
                    </button>
                    <button type='button' className='geo-viewer__btn geo-viewer__btn--zoom' title='Réinitialiser le zoom (0)'
                        onClick={() => { setZoom(ZOOM_MIN); setNorm(ZERO); }}>
                        {zoom} %
                    </button>
                    <button type='button' className='geo-viewer__btn' aria-label='Zoom avant' title='Zoom avant (+)'
                        disabled={zoom >= ZOOM_MAX} onClick={() => zoomBy(ZOOM_STEP)}>
                        <span className='codicon codicon-zoom-in' aria-hidden='true' />
                    </button>
                    {pair ? (
                        <>
                            <button
                                type='button'
                                className={`geo-viewer__btn geo-viewer__btn--labelled${compareOpen ? ' is-active' : ''}`}
                                aria-pressed={compareOpen}
                                title="Comparer l'image originale et sa dérivée"
                                onClick={() => setCompareOpen(v => !v)}
                            >
                                <span className='codicon codicon-split-horizontal' aria-hidden='true' /> Comparer
                            </button>
                            {compareOpen && pair.derived.length > 1 ? (
                                <label className='geo-viewer__derived-picker'>
                                    <span className='geo-viewer__sr'>Version dérivée</span>
                                    <select
                                        value={compareImage?.id}
                                        onChange={e => setCompareId(Number(e.target.value))}
                                        aria-label='Version dérivée à comparer'
                                    >
                                        {pair.derived.map(d => <option key={d.id} value={d.id}>{props.titleOf(d)}</option>)}
                                    </select>
                                </label>
                            ) : undefined}
                        </>
                    ) : undefined}
                    <span className='geo-viewer__meta'>
                        {actionImage.mime_type ? `${actionImage.mime_type} · ` : ''}
                        {props.formatByteSize(actionImage.byte_size)}
                        {` · ${actionImage.stored ? 'Local' : 'Non stockée'}`}
                    </span>
                </div>

                {compareOpen && pair && compareImage ? (
                    <div className='geo-viewer__compare'>
                        {paneOf(pair.original, `Originale : ${props.titleOf(pair.original)}`)}
                        {paneOf(compareImage, `Dérivée : ${props.titleOf(compareImage)}`)}
                    </div>
                ) : missing ? (
                    <div className='geo-viewer__missing'>
                        <span className='codicon codicon-warning' aria-hidden='true' />
                        <strong>Fichier local indisponible</strong>
                    </div>
                ) : (
                    <div className='geo-viewer__stage-wrap'>
                        {paneOf(image, title)}
                    </div>
                )}

                <footer className='geo-viewer__foot'>
                    {compareImage ? (
                        <span className='geo-viewer__foot-target'>Pour : {props.titleOf(actionImage)}</span>
                    ) : undefined}
                    <button type='button' className='geo-viewer__btn geo-viewer__btn--labelled'
                        onClick={() => props.onEdit(actionImage.id)} disabled={props.isMissing(actionImage)}>
                        <span className='codicon codicon-edit' aria-hidden='true' /> Éditer
                    </button>
                    {props.onObserve ? (
                        <button type='button' className='geo-viewer__btn geo-viewer__btn--labelled' onClick={() => props.onObserve?.(actionImage)}>
                            <span className='codicon codicon-note' aria-hidden='true' /> Carnet
                        </button>
                    ) : undefined}
                    {props.onToggleChat ? (
                        <button
                            type='button'
                            className={`geo-viewer__btn geo-viewer__btn--labelled${chatSelected ? ' is-active' : ''}`}
                            aria-pressed={chatSelected}
                            aria-label={`${chatSelected ? 'Retirer' : 'Sélectionner'} pour le chat : ${props.titleOf(actionImage)}`}
                            title='Sélection chat IA (aucun envoi automatique)'
                            onClick={() => props.onToggleChat?.(actionImage.id)}
                        >
                            <span className={`codicon ${chatSelected ? 'codicon-check' : 'codicon-comment-discussion'}`} aria-hidden='true' />
                            {chatSelected ? 'Dans le chat' : 'Chat IA'}
                        </button>
                    ) : undefined}
                </footer>
            </div>
        </dialog>
    );
};
