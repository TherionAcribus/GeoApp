// Atelier stégano (spec : documentation/steganographie-spec.md, lots 2 à 6).
// Exploration visuelle à la StegSolve : plans de bits, canaux, transparence,
// inspection d'un pixel. Toutes les vues sont calculées par le backend
// (`/api/geocache-images/<id>/steg/...`) : un <canvas> perdrait le RVB des
// pixels transparents et appliquerait le profil couleur du fichier.

import * as React from 'react';
import { inject, injectable } from '@theia/core/shared/inversify';
import { ReactWidget } from '@theia/core/lib/browser/widgets/react-widget';
import { StatefulWidget } from '@theia/core/lib/browser/shell/shell-layout-restorer';
import { MessageService } from '@theia/core/lib/common/message-service';
import { PluginExecutorContribution } from '@mysterai/theia-plugins/lib/browser/plugins-contribution';
import '../../src/browser/style/geocache-steg-workshop.css';

export interface StegWorkshopTarget {
    tab?: 'planes' | 'colors' | 'extract' | 'compare';
    view?: { t: string; c?: string; bit?: number };
    extract?: Record<string, unknown>;
    frame?: number;
}

export interface StegWorkshopContext {
    backendBaseUrl: string;
    geocacheId: number;
    imageId: number;
    imageTitle?: string;
    /** Indice à montrer à l'ouverture (depuis l'inspecteur de la galerie). */
    target?: StegWorkshopTarget;
    /** Change à chaque ouverture ciblée : l'atelier repart de cette cible. */
    requestId?: number;
}

interface WorkshopViewParams {
    t: string;
    c?: string;
    bit?: number;
    color?: string;
    tol?: number;
    seed?: number;
    bits?: number;
    index?: number;
    /** Comparaison (lot 6) : image de la galerie comparée, sa frame, gain de la différence, opacité. */
    other?: number;
    other_frame?: number;
    gain?: number;
    opacity?: number;
}

const COMPARE_TRANSFORMS = ['xor', 'diff', 'overlay'];
const isComparison = (params: WorkshopViewParams): boolean => COMPARE_TRANSFORMS.includes(params.t);

interface ColorEntry {
    hex: string;
    count: number;
    rare: boolean;
    near: { hex: string; count: number } | null;
    cohesion: number | null;
}

interface PaletteEntry {
    index: number;
    hex: string;
    alpha: number;
    count: number;
    duplicates: number[];
    near: number[];
}

interface ColorReport {
    total_pixels: number;
    distinct_colors: number | null;
    listing: 'all' | 'rare' | 'too_many';
    singletons: number | null;
    colors: ColorEntry[];
    palette: { size: number; used: number; entries: PaletteEntry[] } | null;
    alerts: string[];
    histograms: Record<string, number[]>;
}

type SideTab = 'planes' | 'colors' | 'extract' | 'compare';

const CHANNEL_LABELS: Record<string, string> = {
    R: 'rouge', G: 'vert', B: 'bleu', A: 'alpha', L: 'gris', I: 'indice de palette',
};

/** Intitulé d'une vue hors de la suite de navigation (mêmes libellés que le backend). */
const customViewLabel = (params: WorkshopViewParams): string => {
    switch (params.t) {
        case 'color_isolate': return `Couleur #${params.color} ± ${params.tol ?? 0}`;
        case 'index_isolate': return `Indice de palette ${params.index}`;
        case 'amplify': {
            const n = params.bits ?? 1;
            return `Canal ${CHANNEL_LABELS[params.c ?? ''] ?? params.c} amplifié (${n} bit${n > 1 ? 's faibles' : ' faible'})`;
        }
        case 'random_colormap': return (params.seed ?? 1) > 1 ? `Palette aléatoire (tirage ${params.seed})` : 'Palette aléatoire';
        case 'palette_index': return (params.seed ?? 1) > 1 ? `Indices de palette (tirage ${params.seed})` : 'Indices de palette';
        default: return params.t;
    }
};

const sameParams = (a: WorkshopViewParams, b: WorkshopViewParams): boolean =>
    a.t === b.t && a.c === b.c && a.bit === b.bit && a.color === b.color && a.tol === b.tol
    && (a.seed ?? 1) === (b.seed ?? 1) && a.bits === b.bits && a.index === b.index
    && a.other === b.other && (a.other_frame ?? 0) === (b.other_frame ?? 0) && a.gain === b.gain && a.opacity === b.opacity;

interface WorkshopView {
    id: string;
    label: string;
    params: WorkshopViewParams;
}

interface WorkshopChannel {
    id: string;
    label: string;
    bits: number;
}

interface WorkshopInfo {
    format: string | null;
    width: number;
    height: number;
    mode: string | null;
    bit_depth: number | null;
    frame_count: number;
    channels: WorkshopChannel[];
    views: WorkshopView[];
    warnings: string[];
}

interface PixelInfo {
    x: number;
    y: number;
    values: { channel: string; label: string; value: number; bits: number; binary: string }[];
    hex: string;
    alpha: number;
}

interface ActionResult {
    title: string;
    text?: string;
}

type BusyAction = 'derive' | 'qr' | 'ocr' | null;

/** Image de la galerie proposée à la comparaison. */
interface GalleryImageRef {
    id: number;
    title: string;
    url: string;
    derivationType: string;
}

interface CompareChoice {
    image: GalleryImageRef;
    frame: number;
}

interface CompareBox {
    x0: number;
    y0: number;
    x1: number;
    y1: number;
}

interface CompareStats {
    same_size: boolean;
    error?: string;
    other: { id: number; format: string | null; width: number; height: number; frame_count: number; warnings: string[] };
    identical?: boolean;
    total_pixels?: number;
    differing_pixels?: number;
    differing_ratio?: number;
    alpha_only_pixels?: number;
    max_delta?: number;
    bbox?: CompareBox | null;
    notes?: string[];
}

/** Nom de l'image comparée dans les intitulés (mêmes libellés que le backend). */
const comparisonName = (choice: CompareChoice, otherFrameCount: number, imageId: number): string => {
    const self = choice.image.id === imageId;
    let name = self ? 'la frame' : (choice.image.title ? `« ${choice.image.title} »` : `l'image #${choice.image.id}`);
    if (otherFrameCount > 1) {
        name += self ? ` ${choice.frame + 1}` : `, frame ${choice.frame + 1}`;
    }
    return name;
};

const comparisonLabel = (params: WorkshopViewParams, name: string): string => {
    if (params.t === 'xor') {
        return `XOR avec ${name}`;
    }
    if (params.t === 'diff') {
        return `Différence avec ${name} (${params.gain === undefined ? 'gain automatique' : `gain × ${params.gain}`})`;
    }
    return `Superposition de ${name} (${params.opacity ?? 50} %)`;
};

const MIN_ZOOM = 0.05;
const MAX_ZOOM = 32;
const DRAG_THRESHOLD = 4;

@injectable()
export class GeocacheStegWorkshopWidget extends ReactWidget implements StatefulWidget {
    static readonly ID = 'geocache.steg.workshop.widget';

    protected context: StegWorkshopContext | null = null;

    constructor(
        @inject(MessageService) protected readonly messages: MessageService,
        @inject(PluginExecutorContribution) protected readonly pluginExecutor: PluginExecutorContribution,
    ) {
        super();
        this.id = GeocacheStegWorkshopWidget.ID;
        this.title.label = 'Atelier stégano';
        this.title.caption = 'Atelier stégano';
        this.title.closable = true;
        this.title.iconClass = 'codicon codicon-eye';
        this.addClass('geoapp-steg-workshop-widget');
        this.node.tabIndex = 0;
    }

    setContext(context: StegWorkshopContext): void {
        this.context = context;
        const name = context.imageTitle ? context.imageTitle : `#${context.imageId}`;
        this.title.label = `Stégano — ${name}`;
        this.title.caption = `Atelier stégano : ${name}`;
        this.update();
    }

    protected override onActivateRequest(msg: any): void {
        super.onActivateRequest(msg);
        this.node.focus();
    }

    // Restauration de l'onglet au redémarrage de l'application.
    storeState(): object | undefined {
        if (!this.context) {
            return undefined;
        }
        const { target: _target, requestId: _requestId, ...context } = this.context;
        return context;
    }

    restoreState(state: object): void {
        const context = state as Partial<StegWorkshopContext>;
        if (context && typeof context.imageId === 'number' && typeof context.geocacheId === 'number' && context.backendBaseUrl) {
            this.setContext(context as StegWorkshopContext);
        }
    }

    /** Ouvre le MetaSolver sur un texte extrait, dans le contexte de la géocache. */
    protected async sendToMetasolver(text: string): Promise<void> {
        const context = this.context;
        if (!context) {
            return;
        }
        try {
            const res = await fetch(`${context.backendBaseUrl}/api/geocaches/${context.geocacheId}`, { credentials: 'include' });
            const data = res.ok ? await res.json() as Record<string, any> : {};
            const latitude = typeof data.latitude === 'number' ? data.latitude : undefined;
            const longitude = typeof data.longitude === 'number' ? data.longitude : undefined;
            await this.pluginExecutor.openWithContext({
                geocacheId: context.geocacheId,
                gcCode: String(data.gc_code || `#${context.geocacheId}`),
                name: String(data.name || context.imageTitle || 'Géocache'),
                coordinates: latitude !== undefined && longitude !== undefined
                    ? { latitude, longitude, coordinatesRaw: data.coordinates_raw || undefined }
                    : undefined,
                selectedText: text,
            }, 'metasolver', false, false);
        } catch (e) {
            this.messages.error(`Impossible d'ouvrir le MetaSolver : ${String(e)}`);
        }
    }

    protected render(): React.ReactNode {
        if (!this.context) {
            return <div className='geoapp-steg-workshop-empty'>Aucune image.</div>;
        }
        return (
            <StegWorkshopView
                key={`${this.context.imageId}-${this.context.requestId ?? 0}`}
                context={this.context}
                hostNode={this.node}
                messages={this.messages}
                onSendToMetasolver={text => { void this.sendToMetasolver(text); }}
            />
        );
    }
}

interface StegWorkshopViewProps {
    context: StegWorkshopContext;
    hostNode: HTMLElement;
    messages: MessageService;
    onSendToMetasolver: (text: string) => void;
}

const viewQuery = (params: WorkshopViewParams, frame: number): string => {
    const query = new URLSearchParams({ t: params.t, frame: String(frame) });
    for (const key of ['c', 'bit', 'color', 'tol', 'seed', 'bits', 'index', 'other', 'other_frame', 'gain', 'opacity'] as const) {
        const value = params[key];
        if (value !== undefined) {
            query.set(key, String(value));
        }
    }
    return query.toString();
};

const readError = async (res: Response): Promise<string> => {
    try {
        const body = await res.json() as { error?: string };
        return body.error || `HTTP ${res.status}`;
    } catch {
        return `HTTP ${res.status}`;
    }
};

const StegWorkshopView: React.FC<StegWorkshopViewProps> = ({ context, hostNode, messages, onSendToMetasolver }) => {
    const { backendBaseUrl, geocacheId, imageId } = context;
    const apiBase = `${backendBaseUrl}/api/geocache-images/${imageId}/steg`;

    const [info, setInfo] = React.useState<WorkshopInfo | null>(null);
    const [error, setError] = React.useState<string | null>(null);
    const target = context.target;
    const [frame, setFrame] = React.useState(target?.frame ?? 0);
    const [viewIndex, setViewIndex] = React.useState(0);
    const [zoom, setZoom] = React.useState<number | null>(null);
    const [invertDisplay, setInvertDisplay] = React.useState(false);
    const [imageLoading, setImageLoading] = React.useState(true);
    const [imageError, setImageError] = React.useState<string | null>(null);
    const [pixel, setPixel] = React.useState<PixelInfo | null>(null);
    const [busy, setBusy] = React.useState<BusyAction>(null);
    const [actionResult, setActionResult] = React.useState<ActionResult | null>(null);
    // Vue hors de la suite de navigation (couleur isolée, nouveau tirage…).
    const [customView, setCustomView] = React.useState<WorkshopView | null>(null);
    const [sideTab, setSideTab] = React.useState<SideTab>(target?.tab ?? 'planes');
    const targetAppliedRef = React.useRef(false);
    const [colorReport, setColorReport] = React.useState<ColorReport | null>(null);
    const [colorReportFrame, setColorReportFrame] = React.useState<number | null>(null);
    const [colorError, setColorError] = React.useState<string | null>(null);
    const [tolerance, setTolerance] = React.useState(0);
    const [amplifyChannel, setAmplifyChannel] = React.useState('R');
    const [amplifyBits, setAmplifyBits] = React.useState(1);
    const [showAllColors, setShowAllColors] = React.useState(false);
    const nextSeedRef = React.useRef(2);
    // Comparaison (lot 6) : image choisie, écarts, clignotement.
    const [compareWith, setCompareWith] = React.useState<CompareChoice | null>(null);
    const [compareStats, setCompareStats] = React.useState<CompareStats | null>(null);
    const [compareError, setCompareError] = React.useState<string | null>(null);
    const [blink, setBlink] = React.useState<{ auto: boolean; showOther: boolean } | null>(null);
    const [otherPixel, setOtherPixel] = React.useState<PixelInfo | null>(null);

    const stageRef = React.useRef<HTMLDivElement | null>(null);
    const imgRef = React.useRef<HTMLImageElement | null>(null);
    const dragRef = React.useRef<{ x: number; y: number; left: number; top: number; moved: boolean } | null>(null);
    const pendingScrollRef = React.useRef<{ left: number; top: number } | null>(null);
    const currentViewIdRef = React.useRef<string | null>(null);

    // Chargement des informations (et des vues propres à la frame).
    React.useEffect(() => {
        let cancelled = false;
        setError(null);
        fetch(`${apiBase}/info?frame=${frame}`, { credentials: 'include' })
            .then(async res => {
                if (!res.ok) {
                    throw new Error(await readError(res));
                }
                return res.json() as Promise<WorkshopInfo>;
            })
            .then(next => {
                if (cancelled) {
                    return;
                }
                setInfo(next);
                // Garde la même vue en changeant de frame quand elle existe encore.
                const keep = currentViewIdRef.current ? next.views.findIndex(v => v.id === currentViewIdRef.current) : -1;
                setViewIndex(keep >= 0 ? keep : 0);
            })
            .catch(e => {
                if (!cancelled) {
                    setError(String(e instanceof Error ? e.message : e));
                }
            });
        return () => { cancelled = true; };
    }, [apiBase, frame]);

    const views = info?.views ?? [];
    const listedView = views[Math.min(viewIndex, Math.max(0, views.length - 1))] as WorkshopView | undefined;
    const view = customView ?? listedView;
    currentViewIdRef.current = listedView?.id ?? null;
    const viewRef = React.useRef<WorkshopView | undefined>(view);
    viewRef.current = view;
    const imageUrl = view ? `${apiBase}/render?${viewQuery(view.params, frame)}` : '';

    // Clignotement : alterne les deux images telles qu'affichées (superposition à 0 et 100 %).
    const canCompare = Boolean(compareWith && compareStats?.same_size);
    const blinkUrl = (showOther: boolean): string => (compareWith
        ? `${apiBase}/render?${viewQuery({ t: 'overlay', other: compareWith.image.id, other_frame: compareWith.frame, opacity: showOther ? 100 : 0 }, frame)}`
        : '');
    const displayUrl = blink && canCompare ? blinkUrl(blink.showOther) : imageUrl;
    const blinkActiveRef = React.useRef(false);
    blinkActiveRef.current = Boolean(blink);

    React.useEffect(() => {
        // Pendant le clignotement, les deux images sont préchargées : pas d'image estompée.
        if (!blink) {
            setImageLoading(true);
        }
        setImageError(null);
    }, [displayUrl]);

    React.useEffect(() => {
        if (!blink?.auto) {
            return;
        }
        const timer = window.setInterval(() => setBlink(b => (b ? { ...b, showOther: !b.showOther } : b)), 500);
        return () => window.clearInterval(timer);
    }, [blink?.auto]);

    React.useEffect(() => {
        if (!canCompare) {
            setBlink(null);
        }
    }, [canCompare]);

    // Précharge les vues voisines : les flèches répondent sans attente.
    React.useEffect(() => {
        if (!views.length) {
            return;
        }
        for (const offset of [1, -1, 2]) {
            const neighbour = views[(viewIndex + offset + views.length) % views.length];
            const img = new Image();
            img.src = `${apiBase}/render?${viewQuery(neighbour.params, frame)}`;
        }
    }, [views, viewIndex, apiBase, frame]);

    const goTo = React.useCallback((delta: number) => {
        if (!views.length) {
            return;
        }
        // Depuis une vue personnalisée, les flèches reprennent la suite là où on l'avait quittée.
        setBlink(null);
        setCustomView(null);
        setViewIndex(index => (index + delta + views.length) % views.length);
    }, [views.length]);

    const jumpToView = React.useCallback((params: WorkshopViewParams, label?: string) => {
        setBlink(null);
        const index = views.findIndex(v => sameParams(v.params, params));
        if (index >= 0) {
            setCustomView(null);
            setViewIndex(index);
        } else {
            setCustomView({ id: `custom-${viewQuery(params, 0)}`, label: label ?? customViewLabel(params), params });
        }
    }, [views]);
    const jumpToViewRef = React.useRef(jumpToView);
    jumpToViewRef.current = jumpToView;

    // Écarts avec l'image comparée ; la vue suit la nouvelle image (Différence par défaut).
    React.useEffect(() => {
        setCompareStats(null);
        setCompareError(null);
        setOtherPixel(null);
        if (!compareWith) {
            const current = viewRef.current;
            if (current && isComparison(current.params)) {
                jumpToViewRef.current({ t: 'original' });
            }
            return;
        }
        let cancelled = false;
        fetch(`${apiBase}/compare?other=${compareWith.image.id}&frame=${frame}&other_frame=${compareWith.frame}`, { credentials: 'include' })
            .then(async res => {
                if (!res.ok) {
                    throw new Error(await readError(res));
                }
                return res.json() as Promise<CompareStats>;
            })
            .then(stats => {
                if (cancelled) {
                    return;
                }
                setCompareStats(stats);
                const current = viewRef.current;
                const showingComparison = Boolean(current && isComparison(current.params));
                if (!stats.same_size) {
                    if (showingComparison) {
                        jumpToViewRef.current({ t: 'original' });
                    }
                    return;
                }
                if (stats.identical && !showingComparison) {
                    return;
                }
                const base: WorkshopViewParams = showingComparison && current ? current.params : { t: 'diff' };
                const params = { ...base, other: compareWith.image.id, other_frame: compareWith.frame };
                jumpToViewRef.current(params, comparisonLabel(params, comparisonName(compareWith, stats.other.frame_count, imageId)));
            })
            .catch(e => {
                if (!cancelled) {
                    setCompareError(String(e instanceof Error ? e.message : e));
                }
            });
        return () => { cancelled = true; };
    }, [compareWith, frame, apiBase, imageId]);

    const showComparison = React.useCallback((params: WorkshopViewParams) => {
        if (!compareWith || !compareStats?.same_size) {
            return;
        }
        const full = { ...params, other: compareWith.image.id, other_frame: compareWith.frame };
        jumpToView(full, comparisonLabel(full, comparisonName(compareWith, compareStats.other.frame_count, imageId)));
    }, [compareWith, compareStats, imageId, jumpToView]);

    const preloadBlink = (): void => {
        for (const showOther of [false, true]) {
            const img = new Image();
            img.src = blinkUrl(showOther);
        }
    };

    /** Lance ou arrête le clignotement automatique (toutes les 500 ms) ; l'arrêt rend la vue en cours. */
    const toggleAutoBlink = (): void => {
        if (!canCompare) {
            return;
        }
        if (blink?.auto) {
            setBlink(null);
        } else {
            preloadBlink();
            setBlink({ auto: true, showOther: blink?.showOther ?? false });
        }
    };

    /** Barre d'espace : bascule à la main d'une image à l'autre. */
    const stepBlink = React.useCallback((): boolean => {
        if (!canCompare) {
            return false;
        }
        setBlink(b => (b ? { auto: false, showOther: !b.showOther } : { auto: false, showOther: true }));
        return true;
    }, [canCompare]);

    /** Zoom sur la zone où les images diffèrent. */
    const zoomToBox = (box: CompareBox): void => {
        const stage = stageRef.current;
        if (!stage) {
            return;
        }
        const width = Math.max(1, box.x1 - box.x0);
        const height = Math.max(1, box.y1 - box.y0);
        const next = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Math.min(stage.clientWidth / width, stage.clientHeight / height) * 0.7));
        pendingScrollRef.current = {
            left: (box.x0 + width / 2) * next - stage.clientWidth / 2,
            top: (box.y0 + height / 2) * next - stage.clientHeight / 2,
        };
        setZoom(next);
    };

    /** Nouveau tirage de la palette aléatoire (ou des couleurs d'indices, si c'est la vue affichée). */
    const reroll = React.useCallback(() => {
        const t = view?.params.t === 'palette_index' ? 'palette_index' : 'random_colormap';
        const seed = nextSeedRef.current++;
        jumpToView({ t, seed });
    }, [view, jumpToView]);

    // Vue de l'indice, appliquée une fois les vues connues.
    React.useEffect(() => {
        if (targetAppliedRef.current || !views.length || !target?.view) {
            return;
        }
        targetAppliedRef.current = true;
        jumpToView(target.view);
    }, [views, target, jumpToView]);

    const isolateColor = React.useCallback((hex: string, tol: number = tolerance) => {
        jumpToView({ t: 'color_isolate', color: hex.replace('#', '').toUpperCase(), tol });
    }, [jumpToView, tolerance]);

    // La tolérance s'applique tout de suite à la couleur isolée affichée.
    const changeTolerance = (value: number): void => {
        setTolerance(value);
        if (view?.params.t === 'color_isolate' && view.params.color) {
            isolateColor(view.params.color, value);
        }
    };

    // Inventaire des couleurs : chargé à la première ouverture de l'onglet, par frame.
    React.useEffect(() => {
        if (sideTab !== 'colors' || colorReportFrame === frame) {
            return;
        }
        let cancelled = false;
        setColorError(null);
        setColorReport(null);
        fetch(`${apiBase}/colors?frame=${frame}`, { credentials: 'include' })
            .then(async res => {
                if (!res.ok) {
                    throw new Error(await readError(res));
                }
                return res.json() as Promise<ColorReport>;
            })
            .then(report => {
                if (!cancelled) {
                    setColorReport(report);
                    setColorReportFrame(frame);
                }
            })
            .catch(e => {
                if (!cancelled) {
                    setColorError(String(e instanceof Error ? e.message : e));
                }
            });
        return () => { cancelled = true; };
    }, [sideTab, frame, colorReportFrame, apiBase]);

    // Clavier : écouté sur le nœud du widget (qui reçoit le focus à l'activation).
    React.useEffect(() => {
        const onKeyDown = (event: KeyboardEvent): void => {
            const target = event.target as HTMLElement | null;
            if (target && ['INPUT', 'SELECT', 'TEXTAREA'].includes(target.tagName)) {
                return;
            }
            if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
                goTo(1);
            } else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
                goTo(-1);
            } else if (event.key === '0') {
                setZoom(null);
            } else if (event.key === '1') {
                setZoom(1);
            } else if (event.key === 'i' || event.key === 'I') {
                setInvertDisplay(value => !value);
            } else if (event.key === 'r' || event.key === 'R') {
                reroll();
            } else if (event.key === ' ') {
                if (!stepBlink()) {
                    return;
                }
            } else if (event.key === 'Escape' && blinkActiveRef.current) {
                setBlink(null);
            } else {
                return;
            }
            event.preventDefault();
        };
        hostNode.addEventListener('keydown', onKeyDown);
        return () => hostNode.removeEventListener('keydown', onKeyDown);
    }, [hostNode, goTo, reroll, stepBlink]);

    // Zoom à la molette autour du curseur (écouteur natif pour pouvoir bloquer le défilement).
    React.useEffect(() => {
        const stage = stageRef.current;
        if (!stage) {
            return;
        }
        const onWheel = (event: WheelEvent): void => {
            const img = imgRef.current;
            if (!img || !img.naturalWidth) {
                return;
            }
            event.preventDefault();
            const rect = img.getBoundingClientRect();
            const current = rect.width / img.naturalWidth;
            const factor = event.deltaY < 0 ? 1.25 : 0.8;
            const next = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, current * factor));
            // Point de l'image sous le curseur, à garder immobile après le zoom.
            const imageX = (event.clientX - rect.left) / current;
            const imageY = (event.clientY - rect.top) / current;
            const stageRect = stage.getBoundingClientRect();
            const cursorX = event.clientX - stageRect.left;
            const cursorY = event.clientY - stageRect.top;
            pendingScrollRef.current = { left: imageX * next - cursorX, top: imageY * next - cursorY };
            setZoom(next);
        };
        stage.addEventListener('wheel', onWheel, { passive: false });
        return () => stage.removeEventListener('wheel', onWheel);
    }, [info]);

    React.useLayoutEffect(() => {
        const stage = stageRef.current;
        const pending = pendingScrollRef.current;
        if (stage && pending) {
            stage.scrollLeft = Math.max(0, pending.left);
            stage.scrollTop = Math.max(0, pending.top);
            pendingScrollRef.current = null;
        }
    }, [zoom]);

    const inspectPixel = React.useCallback(async (clientX: number, clientY: number) => {
        const img = imgRef.current;
        if (!img || !img.naturalWidth) {
            return;
        }
        const rect = img.getBoundingClientRect();
        const x = Math.floor((clientX - rect.left) / rect.width * img.naturalWidth);
        const y = Math.floor((clientY - rect.top) / rect.height * img.naturalHeight);
        if (x < 0 || y < 0 || x >= img.naturalWidth || y >= img.naturalHeight) {
            return;
        }
        try {
            const res = await fetch(`${apiBase}/pixel?x=${x}&y=${y}&frame=${frame}`, { credentials: 'include' });
            if (!res.ok) {
                throw new Error(await readError(res));
            }
            setPixel(await res.json() as PixelInfo);
            setOtherPixel(null);
            if (compareWith && compareStats?.same_size) {
                const other = await fetch(
                    `${backendBaseUrl}/api/geocache-images/${compareWith.image.id}/steg/pixel?x=${x}&y=${y}&frame=${compareWith.frame}`,
                    { credentials: 'include' },
                );
                if (other.ok) {
                    setOtherPixel(await other.json() as PixelInfo);
                }
            }
        } catch (e) {
            messages.error(`Pixel illisible : ${String(e)}`);
        }
    }, [apiBase, backendBaseUrl, frame, messages, compareWith, compareStats]);

    const onMouseDown = (event: React.MouseEvent<HTMLDivElement>): void => {
        if (event.button !== 0 || !stageRef.current) {
            return;
        }
        dragRef.current = {
            x: event.clientX,
            y: event.clientY,
            left: stageRef.current.scrollLeft,
            top: stageRef.current.scrollTop,
            moved: false,
        };
    };

    const onMouseMove = (event: React.MouseEvent<HTMLDivElement>): void => {
        const drag = dragRef.current;
        const stage = stageRef.current;
        if (!drag || !stage) {
            return;
        }
        const dx = event.clientX - drag.x;
        const dy = event.clientY - drag.y;
        if (!drag.moved && Math.abs(dx) + Math.abs(dy) < DRAG_THRESHOLD) {
            return;
        }
        drag.moved = true;
        stage.scrollLeft = drag.left - dx;
        stage.scrollTop = drag.top - dy;
    };

    const onMouseUp = (event: React.MouseEvent<HTMLDivElement>): void => {
        const drag = dragRef.current;
        dragRef.current = null;
        if (drag && !drag.moved && event.target === imgRef.current) {
            void inspectPixel(event.clientX, event.clientY);
        }
    };

    // ------------------------------------------------------------------
    // Actions sur la vue en cours
    // ------------------------------------------------------------------

    const notifyGallery = (): void => {
        window.dispatchEvent(new CustomEvent('geoapp-geocache-images-updated', { detail: { geocacheId } }));
    };

    const deriveCurrentView = async (): Promise<any> => {
        if (!view) {
            throw new Error('Aucune vue');
        }
        const res = await fetch(`${apiBase}/derive`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            credentials: 'include',
            body: JSON.stringify({ ...view.params, frame }),
        });
        if (!res.ok) {
            throw new Error(await readError(res));
        }
        return res.json();
    };

    const resolveUrl = (url: string): string => (url.startsWith('http') ? url : `${backendBaseUrl}${url.startsWith('/') ? '' : '/'}${url}`);

    const runImagePlugin = async (pluginName: 'qr_code_detector' | 'easyocr_ocr', derived: any): Promise<any> => {
        const res = await fetch(`${backendBaseUrl}/api/plugins/${pluginName}/execute`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            credentials: 'include',
            body: JSON.stringify({
                inputs: { geocache_id: geocacheId, images: [{ url: resolveUrl(derived.url) }], language: 'auto' },
            }),
        });
        if (!res.ok) {
            throw new Error(await readError(res));
        }
        return res.json();
    };

    const patchImage = async (id: number, payload: Record<string, unknown>): Promise<void> => {
        const res = await fetch(`${backendBaseUrl}/api/geocache-images/${id}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            credentials: 'include',
            body: JSON.stringify(payload),
        });
        if (!res.ok) {
            throw new Error(await readError(res));
        }
    };

    const runAction = async (action: Exclude<BusyAction, null>): Promise<void> => {
        if (busy || !view) {
            return;
        }
        setBusy(action);
        try {
            const derived = await deriveCurrentView();
            const derivedName = derived.title || `#${derived.id}`;
            if (action === 'derive') {
                setActionResult({ title: `Image dérivée enregistrée dans la galerie : ${derivedName}` });
                messages.info('Vue enregistrée comme image dérivée');
            } else if (action === 'qr') {
                const result = await runImagePlugin('qr_code_detector', derived);
                const payload = (result?.qr_codes?.[0]?.data ?? '').toString().trim();
                if (payload) {
                    await patchImage(derived.id, { qr_payload: payload });
                    setActionResult({ title: `QR décodé (enregistré sur ${derivedName})`, text: payload });
                } else {
                    setActionResult({ title: `Aucun QR code détecté sur cette vue (dérivée ${derivedName} gardée dans la galerie).` });
                }
            } else {
                const result = await runImagePlugin('easyocr_ocr', derived);
                const items = Array.isArray(result?.results) ? result.results : [];
                const text = items.map((item: any) => (item?.text_output ?? '').toString().trim()).filter(Boolean).join('\n');
                if (text) {
                    await patchImage(derived.id, { ocr_text: text, ocr_language: 'auto' });
                    setActionResult({ title: `Texte lu (enregistré sur ${derivedName})`, text });
                } else {
                    setActionResult({ title: `Aucun texte lu sur cette vue (dérivée ${derivedName} gardée dans la galerie).` });
                }
            }
            notifyGallery();
        } catch (e) {
            messages.error(`Atelier stégano : ${String(e instanceof Error ? e.message : e)}`);
        } finally {
            setBusy(null);
        }
    };

    // ------------------------------------------------------------------
    // Rendu
    // ------------------------------------------------------------------

    if (error) {
        return <div className='geoapp-steg-workshop-error'><span className='codicon codicon-error' /> {error}</div>;
    }
    if (!info || !view) {
        return <div className='geoapp-steg-workshop-empty'><span className='codicon codicon-loading codicon-modifier-spin' /> Ouverture de l'image…</div>;
    }

    const isPlane = view.params.t === 'bitplane';
    // Vues où chaque pixel compte : jamais lissées par le navigateur.
    const isExactView = ['bitplane', 'color_isolate', 'index_isolate', 'palette_index', 'random_colormap', 'amplify', 'xor', 'diff']
        .includes(view.params.t);
    const otherName = compareWith && compareStats ? comparisonName(compareWith, compareStats.other.frame_count, imageId) : '';
    const shownLabel = blink && canCompare ? `Clignotement — ${blink.showOther ? otherName : 'cette image'}` : view.label;
    const imageStyle: React.CSSProperties = zoom === null
        ? { maxWidth: '100%', maxHeight: '100%' }
        : { width: info.width * zoom, height: info.height * zoom, maxWidth: 'none', maxHeight: 'none' };
    if ((zoom ?? 0) > 1 || isExactView) {
        imageStyle.imageRendering = 'pixelated';
    }
    if (invertDisplay) {
        imageStyle.filter = 'invert(1)';
    }

    return (
        <div className='geoapp-steg-workshop'>
            <div className='geoapp-steg-workshop-main'>
                <div className='geoapp-steg-workshop-header'>
                    <button className='theia-button secondary' type='button' onClick={() => goTo(-1)} title='Vue précédente (←)'>
                        <span className='codicon codicon-chevron-left' />
                    </button>
                    <div className='geoapp-steg-workshop-view-label'>
                        {shownLabel}
                        <span className='geoapp-steg-workshop-view-count'>
                            {blink ? (blink.auto ? 'toutes les 500 ms · Espace : à la main · Échap : arrêter' : 'Espace : autre image · Échap : arrêter')
                                : customView ? 'hors de la suite' : `${viewIndex + 1} / ${views.length}`}
                        </span>
                    </div>
                    <button className='theia-button secondary' type='button' onClick={() => goTo(1)} title='Vue suivante (→)'>
                        <span className='codicon codicon-chevron-right' />
                    </button>
                </div>

                {info.warnings.map(warning => (
                    <div key={warning} className='geoapp-steg-workshop-warning'>
                        <span className='codicon codicon-warning' /> {warning}
                    </div>
                ))}

                <div
                    ref={stageRef}
                    className={`geoapp-steg-workshop-stage${zoom === null ? ' is-fit' : ''}`}
                    onMouseDown={onMouseDown}
                    onMouseMove={onMouseMove}
                    onMouseUp={onMouseUp}
                    onMouseLeave={() => { dragRef.current = null; }}
                >
                    <img
                        ref={imgRef}
                        src={displayUrl}
                        alt={shownLabel}
                        draggable={false}
                        style={imageStyle}
                        className={imageLoading ? 'is-loading' : ''}
                        onLoad={() => setImageLoading(false)}
                        onError={() => { setImageLoading(false); setImageError('Cette vue n\'a pas pu être calculée.'); }}
                    />
                    {imageError ? <div className='geoapp-steg-workshop-image-error'>{imageError}</div> : undefined}
                </div>

                <div className='geoapp-steg-workshop-toolbar'>
                    <button className='theia-button secondary' type='button' onClick={() => setZoom(null)} title='Ajuster à la fenêtre (0)'>Ajuster</button>
                    <button className='theia-button secondary' type='button' onClick={() => setZoom(1)} title='Taille réelle (1)'>100 %</button>
                    <span className='geoapp-steg-workshop-zoom'>{zoom === null ? 'ajusté' : `${Math.round(zoom * 100)} %`}</span>
                    <label className='geoapp-steg-workshop-toggle' title="Inverse noir et blanc à l'écran seulement (I)">
                        <input type='checkbox' checked={invertDisplay} onChange={e => setInvertDisplay(e.target.checked)} /> Inverser l'affichage
                    </label>
                    {info.frame_count > 1 ? (
                        <label className='geoapp-steg-workshop-frame'>
                            Frame
                            <select value={frame} onChange={e => setFrame(Number(e.target.value))}>
                                {Array.from({ length: info.frame_count }, (_, i) => <option key={i} value={i}>{i + 1} / {info.frame_count}</option>)}
                            </select>
                        </label>
                    ) : undefined}
                    <span className='geoapp-steg-workshop-spacer' />
                    <button className='theia-button secondary' type='button' disabled={Boolean(busy)} onClick={() => { void runAction('derive'); }}
                        title='Enregistrer cette vue comme image dérivée dans la galerie'>
                        <span className={busy === 'derive' ? 'codicon codicon-loading codicon-modifier-spin' : 'codicon codicon-save'} /> Dérivée
                    </button>
                    <button className='theia-button secondary' type='button' disabled={Boolean(busy)} onClick={() => { void runAction('qr'); }}
                        title='Chercher un QR code dans cette vue'>
                        <span className={busy === 'qr' ? 'codicon codicon-loading codicon-modifier-spin' : 'codicon codicon-key'} /> QR
                    </button>
                    <button className='theia-button secondary' type='button' disabled={Boolean(busy)} onClick={() => { void runAction('ocr'); }}
                        title='Lire le texte de cette vue (EasyOCR)'>
                        <span className={busy === 'ocr' ? 'codicon codicon-loading codicon-modifier-spin' : 'codicon codicon-whole-word'} /> OCR
                    </button>
                </div>
            </div>

            <aside className='geoapp-steg-workshop-side'>
                <section>
                    <h4>Image</h4>
                    <div className='geoapp-steg-workshop-facts'>
                        {[info.format, `${info.width} × ${info.height}`, info.mode, info.bit_depth ? `${info.bit_depth} bits par canal` : null]
                            .filter(Boolean).join(' · ')}
                    </div>
                </section>

                <div className='geoapp-steg-workshop-tabs' role='tablist'>
                    <button type='button' role='tab' aria-selected={sideTab === 'planes'}
                        className={sideTab === 'planes' ? 'is-active' : ''} onClick={() => setSideTab('planes')}>
                        Plans
                    </button>
                    <button type='button' role='tab' aria-selected={sideTab === 'colors'}
                        className={sideTab === 'colors' ? 'is-active' : ''} onClick={() => setSideTab('colors')}>
                        Couleurs
                    </button>
                    <button type='button' role='tab' aria-selected={sideTab === 'extract'}
                        className={sideTab === 'extract' ? 'is-active' : ''} onClick={() => setSideTab('extract')}>
                        Extraction
                    </button>
                    <button type='button' role='tab' aria-selected={sideTab === 'compare'}
                        className={sideTab === 'compare' ? 'is-active' : ''} onClick={() => setSideTab('compare')}>
                        Comparer
                    </button>
                </div>

                {sideTab === 'compare' ? (
                    <ComparePanel
                        backendBaseUrl={backendBaseUrl}
                        geocacheId={geocacheId}
                        imageId={imageId}
                        frameCount={info.frame_count}
                        frame={frame}
                        choice={compareWith}
                        stats={compareStats}
                        error={compareError}
                        view={view}
                        blink={blink}
                        onChoose={setCompareWith}
                        onView={showComparison}
                        onToggleBlink={toggleAutoBlink}
                        onZoomToBox={zoomToBox}
                    />
                ) : sideTab === 'extract' ? (
                    <ExtractionPanel
                        apiBase={apiBase}
                        frame={frame}
                        initial={target?.extract}
                        channels={info.channels}
                        messages={messages}
                        onSendToMetasolver={onSendToMetasolver}
                    />
                ) : sideTab === 'colors' ? (
                    <ColorsPanel
                        report={colorReport}
                        error={colorError}
                        channels={info.channels.filter(c => c.id !== 'I')}
                        view={view}
                        tolerance={tolerance}
                        onTolerance={changeTolerance}
                        amplifyChannel={amplifyChannel}
                        amplifyBits={amplifyBits}
                        onAmplifyChannel={setAmplifyChannel}
                        onAmplifyBits={setAmplifyBits}
                        showAll={showAllColors}
                        onShowAll={() => setShowAllColors(true)}
                        onView={jumpToView}
                        onIsolateColor={hex => isolateColor(hex)}
                        onReroll={reroll}
                    />
                ) : (
                <section>
                    <div className='geoapp-steg-workshop-planes'>
                        {info.channels.map(channel => (
                            <div key={channel.id} className='geoapp-steg-workshop-plane-row'>
                                <button
                                    type='button'
                                    className={`geoapp-steg-workshop-channel${view.params.t === 'channel' && view.params.c === channel.id ? ' is-active' : ''}`}
                                    title={`Canal ${channel.label} complet`}
                                    onClick={() => jumpToView({ t: 'channel', c: channel.id })}
                                >
                                    {channel.id}
                                </button>
                                {Array.from({ length: channel.bits }, (_, i) => channel.bits - 1 - i).map(bit => (
                                    <button
                                        key={bit}
                                        type='button'
                                        className={`geoapp-steg-workshop-plane${isPlane && view.params.c === channel.id && view.params.bit === bit ? ' is-active' : ''}`}
                                        title={`Plan ${channel.label} ${bit}`}
                                        onClick={() => jumpToView({ t: 'bitplane', c: channel.id, bit })}
                                    >
                                        {bit}
                                    </button>
                                ))}
                            </div>
                        ))}
                    </div>
                    <div className='geoapp-steg-workshop-shortcuts'>
                        <button type='button' className='theia-button secondary' onClick={() => jumpToView({ t: 'original' })}>Original</button>
                        <button type='button' className='theia-button secondary' onClick={() => jumpToView({ t: 'inverse' })}>Inversée</button>
                        {info.channels.some(c => c.id === 'A') ? (
                            <button type='button' className='theia-button secondary' onClick={() => jumpToView({ t: 'alpha_reveal' })}
                                title='Couleurs des pixels, transparence ignorée'>
                                Transparence révélée
                            </button>
                        ) : undefined}
                    </div>
                </section>
                )}

                <section>
                    <h4>Pixel</h4>
                    {pixel ? (
                        <div className='geoapp-steg-workshop-pixel'>
                            <div>
                                <span className='geoapp-steg-workshop-swatch' style={{ background: pixel.hex }} />
                                x {pixel.x}, y {pixel.y} · {pixel.hex}{pixel.alpha < 255 ? ` · alpha ${pixel.alpha}` : ''}
                            </div>
                            <table>
                                <tbody>
                                    {pixel.values.map(v => (
                                        <tr key={v.channel}>
                                            <th title={v.label}>{v.channel}</th>
                                            <td>{v.value}</td>
                                            <td className='geoapp-steg-workshop-binary'>{v.binary}</td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                            {otherPixel ? (
                                <div className='geoapp-steg-workshop-other-pixel' title='Même pixel dans l’image comparée'>
                                    <span className='geoapp-steg-workshop-swatch' style={{ background: otherPixel.hex }} />
                                    Image comparée : {otherPixel.hex}{otherPixel.alpha < 255 ? ` · alpha ${otherPixel.alpha}` : ''}
                                    {' · '}{otherPixel.values.map(v => `${v.channel} ${v.value}`).join(' ')}
                                </div>
                            ) : undefined}
                            <button type='button' className='theia-button secondary geoapp-steg-workshop-isolate'
                                onClick={() => isolateColor(pixel.hex)}
                                title='Masque des pixels de cette couleur (tolérance réglable dans l’onglet Couleurs)'>
                                Isoler cette couleur
                            </button>
                        </div>
                    ) : (
                        <div className='geoapp-steg-workshop-hint'>Cliquez sur l'image pour lire les valeurs d'un pixel.</div>
                    )}
                </section>

                {actionResult ? (
                    <section>
                        <h4>Résultat</h4>
                        <div className='geoapp-steg-workshop-result-title'>{actionResult.title}</div>
                        {actionResult.text ? <pre className='geoapp-steg-workshop-result'>{actionResult.text}</pre> : undefined}
                    </section>
                ) : undefined}

                <section className='geoapp-steg-workshop-hint'>
                    ← → : vue précédente / suivante · molette : zoom · glisser : déplacer · 0 : ajuster · 1 : 100 % · I : inverser · R : nouveau tirage de couleurs · Espace : clignotement (onglet Comparer)
                </section>
            </aside>
        </div>
    );
};

// ----------------------------------------------------------------------
// Onglet Couleurs (lot 3)
// ----------------------------------------------------------------------

const LISTED_COLORS = 300;

interface ColorsPanelProps {
    report: ColorReport | null;
    error: string | null;
    channels: WorkshopChannel[];
    view: WorkshopView;
    tolerance: number;
    onTolerance: (value: number) => void;
    amplifyChannel: string;
    amplifyBits: number;
    onAmplifyChannel: (channel: string) => void;
    onAmplifyBits: (bits: number) => void;
    showAll: boolean;
    onShowAll: () => void;
    onView: (params: WorkshopViewParams) => void;
    onIsolateColor: (hex: string) => void;
    onReroll: () => void;
}

const formatCount = (count: number): string => count.toLocaleString('fr-FR');

const ColorsPanel: React.FC<ColorsPanelProps> = props => {
    const { report, error, view } = props;
    const isolated = view.params.t === 'color_isolate' ? `#${view.params.color}` : null;
    const isolatedIndex = view.params.t === 'index_isolate' ? view.params.index : undefined;

    return (
        <section className='geoapp-steg-colors'>
            <div className='geoapp-steg-workshop-shortcuts'>
                <button type='button' className='theia-button secondary' onClick={() => props.onView({ t: 'random_colormap', seed: 1 })}
                    title='Chaque valeur de chaque canal reçoit une valeur au hasard : deux couleurs presque identiques deviennent très différentes'>
                    Palette aléatoire
                </button>
                <button type='button' className='theia-button secondary' onClick={props.onReroll} title='Nouveau tirage (R)'>
                    <span className='codicon codicon-refresh' /> Autre tirage
                </button>
                {report?.palette ? (
                    <button type='button' className='theia-button secondary' onClick={() => props.onView({ t: 'palette_index', seed: 1 })}
                        title='Une couleur par indice de palette : deux indices de même couleur deviennent distincts'>
                        Indices de palette
                    </button>
                ) : undefined}
                <button type='button' className='theia-button secondary' onClick={() => props.onView({ t: 'equalize' })}
                    title='Étire les niveaux pour faire ressortir des écarts de quelques niveaux'>
                    Égalisation
                </button>
            </div>

            <div className='geoapp-steg-colors-amplify'>
                <span>Amplifier</span>
                <select value={props.amplifyChannel} onChange={e => props.onAmplifyChannel(e.target.value)}>
                    {props.channels.map(c => <option key={c.id} value={c.id}>{c.label}</option>)}
                </select>
                <select value={props.amplifyBits} onChange={e => props.onAmplifyBits(Number(e.target.value))}>
                    {[1, 2, 3, 4].map(n => <option key={n} value={n}>{n} bit{n > 1 ? 's' : ''} faible{n > 1 ? 's' : ''}</option>)}
                </select>
                <button type='button' className='theia-button secondary'
                    onClick={() => props.onView({ t: 'amplify', c: props.amplifyChannel, bits: props.amplifyBits })}>
                    Voir
                </button>
            </div>

            <label className='geoapp-steg-colors-tolerance' title='Écart maximal par composante pour isoler une couleur'>
                Tolérance ± {props.tolerance}
                <input type='range' min={0} max={32} value={props.tolerance} onChange={e => props.onTolerance(Number(e.target.value))} />
            </label>

            {error ? <div className='geoapp-steg-workshop-error'>{error}</div> : undefined}
            {!report && !error ? (
                <div className='geoapp-steg-workshop-hint'><span className='codicon codicon-loading codicon-modifier-spin' /> Inventaire des couleurs…</div>
            ) : undefined}

            {report ? (
                <>
                    {report.alerts.length ? (
                        <div className='geoapp-steg-colors-alerts'>
                            {report.alerts.map(alert => (
                                <div key={alert}><span className='codicon codicon-warning' /> {alert}</div>
                            ))}
                        </div>
                    ) : undefined}

                    <Histograms histograms={report.histograms} />

                    {report.palette ? (
                        <>
                            <h4>Palette ({report.palette.used} indice{report.palette.used > 1 ? 's' : ''} utilisé{report.palette.used > 1 ? 's' : ''} sur {report.palette.size})</h4>
                            <div className='geoapp-steg-colors-list'>
                                {report.palette.entries.map(entry => {
                                    const flag = entry.duplicates.length
                                        ? `même couleur que ${entry.duplicates.join(', ')}`
                                        : entry.near.length ? `presque comme ${entry.near.join(', ')}` : '';
                                    return (
                                        <button key={entry.index} type='button'
                                            className={`geoapp-steg-colors-row${flag ? ' is-flagged' : ''}${isolatedIndex === entry.index ? ' is-active' : ''}`}
                                            onClick={() => props.onView({ t: 'index_isolate', index: entry.index })}
                                            title='Afficher les pixels de cet indice'>
                                            <span className='geoapp-steg-colors-index'>{entry.index}</span>
                                            <span className='geoapp-steg-workshop-swatch' style={{ background: entry.hex }} />
                                            <code>{entry.hex}</code>
                                            {entry.alpha < 255 ? <span className='geoapp-steg-colors-flag'>alpha {entry.alpha}</span> : undefined}
                                            <span className='geoapp-steg-colors-count'>{formatCount(entry.count)}</span>
                                            {flag ? <span className='geoapp-steg-colors-flag'>{flag}</span> : undefined}
                                        </button>
                                    );
                                })}
                            </div>
                        </>
                    ) : undefined}

                    <h4>{colorListTitle(report)}</h4>
                    {report.listing === 'too_many' ? (
                        <div className='geoapp-steg-workshop-hint'>
                            Trop de couleurs (photo) : la liste n'aurait pas de sens. Cliquez un pixel puis « Isoler cette couleur ».
                        </div>
                    ) : (
                        <div className='geoapp-steg-colors-list'>
                            {(props.showAll ? report.colors : report.colors.slice(0, LISTED_COLORS)).map(entry => {
                                const flags = [
                                    entry.near ? `presque comme ${entry.near.hex}` : '',
                                    entry.rare ? 'rare' : '',
                                ].filter(Boolean);
                                return (
                                    <button key={entry.hex} type='button'
                                        className={`geoapp-steg-colors-row${entry.near ? ' is-flagged' : ''}${isolated === entry.hex ? ' is-active' : ''}`}
                                        onClick={() => props.onIsolateColor(entry.hex)}
                                        title='Afficher le masque de cette couleur'>
                                        <span className='geoapp-steg-workshop-swatch' style={{ background: entry.hex }} />
                                        <code>{entry.hex}</code>
                                        <span className='geoapp-steg-colors-count'>{formatCount(entry.count)}</span>
                                        {flags.map(flag => <span key={flag} className='geoapp-steg-colors-flag'>{flag}</span>)}
                                    </button>
                                );
                            })}
                            {!props.showAll && report.colors.length > LISTED_COLORS ? (
                                <button type='button' className='theia-button secondary' onClick={props.onShowAll}>
                                    Afficher les {report.colors.length} couleurs
                                </button>
                            ) : undefined}
                        </div>
                    )}
                </>
            ) : undefined}
        </section>
    );
};

const colorListTitle = (report: ColorReport): string => {
    if (report.listing === 'all') {
        return `Couleurs (${formatCount(report.distinct_colors ?? 0)}, de la plus fréquente à la plus rare)`;
    }
    if (report.listing === 'rare') {
        return `Couleurs les plus rares (${formatCount(report.distinct_colors ?? 0)} couleurs, ${formatCount(report.singletons ?? 0)} pixels uniques)`;
    }
    return 'Couleurs';
};

const HISTOGRAM_COLORS: Record<string, string> = {
    R: '#e5484d', G: '#46a758', B: '#3e63dd', A: '#8b8d98',
};

/** Histogramme de chaque canal ; hauteur en racine carrée pour voir aussi les valeurs rares. */
const Histograms: React.FC<{ histograms: Record<string, number[]> }> = ({ histograms }) => (
    <div className='geoapp-steg-colors-histograms'>
        {Object.entries(histograms).map(([channel, counts]) => {
            const peak = Math.sqrt(Math.max(1, ...counts));
            const path = counts
                .map((count, value) => `M${value + 0.5} 40V${40 - (Math.sqrt(count) / peak) * 40}`)
                .join('');
            return (
                <svg key={channel} viewBox='0 0 256 40' preserveAspectRatio='none' role='img'
                    aria-label={`Histogramme du canal ${CHANNEL_LABELS[channel] ?? channel}`}>
                    <path d={path} stroke={HISTOGRAM_COLORS[channel] ?? 'currentColor'} strokeWidth={1} />
                </svg>
            );
        })}
    </div>
);

// ----------------------------------------------------------------------
// Onglet Extraction (lot 4)
// ----------------------------------------------------------------------

interface ExtractionForm {
    channels: string;
    bits: number[];
    bit_order: 'msb' | 'lsb';
    scan: 'rows' | 'columns';
    x_reverse: boolean;
    y_reverse: boolean;
    byte_order: 'msb' | 'lsb';
    offset: number;
    length: 'nul' | 'none' | 'u32be' | 'u32le';
    text: 'auto' | 'utf8' | 'latin1' | 'utf16be' | 'utf16le' | 'stylesuxx';
}

interface ExtractionSummary {
    params_label: string;
    capacity_bytes: number;
    bits_per_pixel: number;
    length: number;
    stop: string;
    header_length: number | null;
    file_type: string | null;
    file_label: string | null;
    text: string | null;
    text_truncated: boolean;
    hex_dump: string;
    coordinates: { formatted?: string } | null;
    looks_encrypted: boolean;
    warnings: string[];
}

const STANDARD_FORM: ExtractionForm = {
    channels: 'RGB', bits: [0], bit_order: 'msb', scan: 'rows', x_reverse: false, y_reverse: false,
    byte_order: 'msb', offset: 0, length: 'nul', text: 'auto',
};

/** Préréglages (mêmes valeurs que `lsb.PRESETS` côté backend). */
const EXTRACTION_PRESETS: Record<string, { label: string; form: ExtractionForm }> = {
    standard: { label: 'Standard (RGB, bit 0, arrêt au premier octet nul)', form: STANDARD_FORM },
    stylesuxx: { label: 'Steganography Online (stylesuxx)', form: { ...STANDARD_FORM, length: 'none', text: 'stylesuxx' } },
    ...Object.fromEntries([1, 2, 3].map(bit => [`bit${bit}`, {
        label: `Standard sur le bit ${bit}`,
        form: { ...STANDARD_FORM, bits: [bit] },
    }])),
};

const STOP_LABELS: Record<string, string> = {
    nul: 'arrêt au premier octet nul',
    length: 'longueur annoncée en tête',
    max: 'plafond de lecture atteint',
    end: 'fin de l’image',
    text: 'fin du texte',
};

const CHANNEL_SHORTCUTS = ['RGB', 'BGR', 'RGBA', 'R', 'G', 'B', 'A', 'L', 'I'];

interface ExtractionPanelProps {
    apiBase: string;
    frame: number;
    /** Réglages d'un indice trouvé par l'analyse : appliqués et lancés à l'ouverture. */
    initial?: Record<string, unknown>;
    channels: WorkshopChannel[];
    messages: MessageService;
    onSendToMetasolver: (text: string) => void;
}

const formFromInitial = (initial: Record<string, unknown>): ExtractionForm => {
    const preset = typeof initial.preset === 'string' ? EXTRACTION_PRESETS[initial.preset] : undefined;
    if (preset) {
        return preset.form;
    }
    const pick = <K extends keyof ExtractionForm>(key: K, allowed?: readonly string[]): ExtractionForm[K] => {
        const value = initial[key];
        if (value === undefined || value === null || (allowed && !allowed.includes(String(value)))) {
            return STANDARD_FORM[key];
        }
        return value as ExtractionForm[K];
    };
    const bits = Array.isArray(initial.bits) ? initial.bits.filter((b): b is number => typeof b === 'number') : STANDARD_FORM.bits;
    return {
        channels: typeof initial.channels === 'string' ? initial.channels : STANDARD_FORM.channels,
        bits: bits.length ? bits : STANDARD_FORM.bits,
        bit_order: pick('bit_order', ['msb', 'lsb']),
        scan: pick('scan', ['rows', 'columns']),
        x_reverse: Boolean(initial.x_reverse),
        y_reverse: Boolean(initial.y_reverse),
        byte_order: pick('byte_order', ['msb', 'lsb']),
        offset: typeof initial.offset === 'number' ? initial.offset : 0,
        length: pick('length', ['nul', 'none', 'u32be', 'u32le']),
        text: pick('text', ['auto', 'utf8', 'latin1', 'utf16be', 'utf16le', 'stylesuxx']),
    };
};

const ExtractionPanel: React.FC<ExtractionPanelProps> = ({ apiBase, frame, initial, channels, messages, onSendToMetasolver }) => {
    const [form, setForm] = React.useState<ExtractionForm>(() => (initial ? formFromInitial(initial) : STANDARD_FORM));
    const [preset, setPreset] = React.useState(() => (
        initial ? (typeof initial.preset === 'string' && EXTRACTION_PRESETS[initial.preset] ? initial.preset : 'custom') : 'standard'
    ));
    const [running, setRunning] = React.useState(false);
    const [summary, setSummary] = React.useState<ExtractionSummary | null>(null);
    const [error, setError] = React.useState<string | null>(null);
    const [showHex, setShowHex] = React.useState(false);

    const available = new Set(channels.map(c => c.id));
    const maxBits = Math.max(8, ...channels.map(c => c.bits));
    const shortcuts = CHANNEL_SHORTCUTS.filter(s => [...s].every(c => available.has(c)));

    const update = (changes: Partial<ExtractionForm>): void => {
        setForm(prev => ({ ...prev, ...changes }));
        setPreset('custom');
    };

    const applyPreset = (name: string): void => {
        setPreset(name);
        const entry = EXTRACTION_PRESETS[name];
        if (entry) {
            setForm(entry.form);
        }
    };

    const toggleBit = (bit: number): void => {
        const bits = form.bits.includes(bit) ? form.bits.filter(b => b !== bit) : [...form.bits, bit].sort((a, b) => a - b);
        if (bits.length) {
            update({ bits });
        }
    };

    const requestBody = (download: boolean): string => JSON.stringify({
        ...form, bits: form.bits.join(','), frame, preset: 'custom', download,
    });

    const run = async (): Promise<void> => {
        setRunning(true);
        setError(null);
        try {
            const res = await fetch(`${apiBase}/extract`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                credentials: 'include',
                body: requestBody(false),
            });
            if (!res.ok) {
                throw new Error(await readError(res));
            }
            setSummary(await res.json() as ExtractionSummary);
        } catch (e) {
            setSummary(null);
            setError(String(e instanceof Error ? e.message : e));
        } finally {
            setRunning(false);
        }
    };

    const download = async (): Promise<void> => {
        try {
            const res = await fetch(`${apiBase}/extract`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                credentials: 'include',
                body: requestBody(true),
            });
            if (!res.ok) {
                throw new Error(await readError(res));
            }
            const disposition = res.headers.get('Content-Disposition') || '';
            const filename = /filename="([^"]+)"/.exec(disposition)?.[1] || 'extraction-lsb.bin';
            const url = URL.createObjectURL(await res.blob());
            try {
                const a = document.createElement('a');
                a.href = url;
                a.download = filename;
                document.body.appendChild(a);
                a.click();
                a.remove();
            } finally {
                URL.revokeObjectURL(url);
            }
        } catch (e) {
            messages.error(`Téléchargement impossible : ${String(e instanceof Error ? e.message : e)}`);
        }
    };

    // Ouvert depuis un indice : l'extraction est lancée tout de suite.
    const autoRunRef = React.useRef(Boolean(initial));
    React.useEffect(() => {
        if (autoRunRef.current) {
            autoRunRef.current = false;
            void run();
        }
    });

    const copyText = async (): Promise<void> => {
        if (summary?.text) {
            await navigator.clipboard.writeText(summary.text);
            messages.info('Texte copié');
        }
    };

    return (
        <section className='geoapp-steg-extract'>
            <label className='geoapp-steg-extract-field'>
                Préréglage
                <select value={preset} onChange={e => applyPreset(e.target.value)}>
                    {Object.entries(EXTRACTION_PRESETS).map(([name, entry]) => <option key={name} value={name}>{entry.label}</option>)}
                    <option value='custom'>Personnalisé</option>
                </select>
            </label>

            <label className='geoapp-steg-extract-field'>
                Canaux, dans l'ordre de lecture
                <input className='theia-input' value={form.channels}
                    onChange={e => update({ channels: e.target.value.toUpperCase().replace(/[^RGBALI]/g, '') })} />
            </label>
            <div className='geoapp-steg-extract-chips'>
                {shortcuts.map(s => (
                    <button key={s} type='button' className={form.channels === s ? 'is-active' : ''} onClick={() => update({ channels: s })}>{s}</button>
                ))}
            </div>

            <div className='geoapp-steg-extract-field'>
                Bits lus dans chaque composante
                <div className='geoapp-steg-extract-chips'>
                    {Array.from({ length: maxBits }, (_, i) => i).map(bit => (
                        <button key={bit} type='button' className={form.bits.includes(bit) ? 'is-active' : ''} onClick={() => toggleBit(bit)}>{bit}</button>
                    ))}
                </div>
            </div>
            {form.bits.length > 1 ? (
                <label className='geoapp-steg-extract-field'>
                    Ordre des bits d'une composante
                    <select value={form.bit_order} onChange={e => update({ bit_order: e.target.value as ExtractionForm['bit_order'] })}>
                        <option value='msb'>Bit fort d'abord</option>
                        <option value='lsb'>Bit faible d'abord</option>
                    </select>
                </label>
            ) : undefined}

            <label className='geoapp-steg-extract-field'>
                Lecture
                <select value={form.scan} onChange={e => update({ scan: e.target.value as ExtractionForm['scan'] })}>
                    <option value='rows'>Ligne par ligne</option>
                    <option value='columns'>Colonne par colonne</option>
                </select>
            </label>
            <div className='geoapp-steg-extract-checks'>
                <label><input type='checkbox' checked={form.x_reverse} onChange={e => update({ x_reverse: e.target.checked })} /> De droite à gauche</label>
                <label><input type='checkbox' checked={form.y_reverse} onChange={e => update({ y_reverse: e.target.checked })} /> De bas en haut</label>
            </div>
            <label className='geoapp-steg-extract-field'>
                Assemblage des octets
                <select value={form.byte_order} onChange={e => update({ byte_order: e.target.value as ExtractionForm['byte_order'] })}>
                    <option value='msb'>Premier bit lu = bit fort (habituel)</option>
                    <option value='lsb'>Premier bit lu = bit faible</option>
                </select>
            </label>
            <label className='geoapp-steg-extract-field'>
                Premier pixel lu
                <input className='theia-input' type='number' min={0} value={form.offset}
                    onChange={e => update({ offset: Math.max(0, Number(e.target.value) || 0) })} />
            </label>
            <label className='geoapp-steg-extract-field'>
                Fin du message
                <select value={form.length} onChange={e => update({ length: e.target.value as ExtractionForm['length'] })}>
                    <option value='nul'>Au premier octet nul</option>
                    <option value='none'>Aucune (tout le flux)</option>
                    <option value='u32be'>Longueur en tête (4 octets, gros-boutiste)</option>
                    <option value='u32le'>Longueur en tête (4 octets, petit-boutiste)</option>
                </select>
            </label>
            <label className='geoapp-steg-extract-field'>
                Décodage du texte
                <select value={form.text} onChange={e => update({ text: e.target.value as ExtractionForm['text'] })}>
                    <option value='auto'>Automatique (UTF-8, sinon Latin-1)</option>
                    <option value='utf8'>UTF-8</option>
                    <option value='latin1'>Latin-1</option>
                    <option value='utf16be'>UTF-16 gros-boutiste</option>
                    <option value='utf16le'>UTF-16 petit-boutiste</option>
                    <option value='stylesuxx'>Steganography Online (largeur variable)</option>
                </select>
            </label>

            <button type='button' className='theia-button' disabled={running || !form.channels} onClick={() => { void run(); }}>
                <span className={running ? 'codicon codicon-loading codicon-modifier-spin' : 'codicon codicon-play'} /> Extraire
            </button>

            {error ? <div className='geoapp-steg-workshop-error'>{error}</div> : undefined}

            {summary ? (
                <div className='geoapp-steg-extract-result'>
                    <div className='geoapp-steg-workshop-hint'>
                        {summary.params_label} · {formatCount(summary.length)} octets lus sur {formatCount(summary.capacity_bytes)} possibles
                        {' · '}{STOP_LABELS[summary.stop] ?? summary.stop}
                        {summary.header_length !== null ? ` (${formatCount(summary.header_length)} octets annoncés)` : ''}
                    </div>
                    {summary.warnings.map(w => <div key={w} className='geoapp-steg-colors-alerts'><span className='codicon codicon-warning' /> {w}</div>)}
                    {summary.file_label ? <div className='geoapp-steg-extract-file'><span className='codicon codicon-file-zip' /> {summary.file_label} reconnu</div> : undefined}
                    {summary.coordinates?.formatted ? (
                        <div className='geoapp-steg-coords'><span className='codicon codicon-location' /> {summary.coordinates.formatted}</div>
                    ) : undefined}
                    {summary.text ? (
                        <pre className='geoapp-steg-workshop-result'>{summary.text}{summary.text_truncated ? '\n…' : ''}</pre>
                    ) : (
                        <div className='geoapp-steg-workshop-hint'>Pas de texte lisible avec ces paramètres.</div>
                    )}
                    <div className='geoapp-steg-workshop-shortcuts'>
                        <button type='button' className='theia-button secondary' onClick={() => { void download(); }} title='Enregistrer le flux extrait (16 Mo au plus)'>
                            <span className='codicon codicon-desktop-download' /> Télécharger
                        </button>
                        {summary.text ? (
                            <button type='button' className='theia-button secondary' onClick={() => { void copyText(); }}>
                                <span className='codicon codicon-copy' /> Copier
                            </button>
                        ) : undefined}
                        {summary.text ? (
                            <button type='button' className={`theia-button ${summary.looks_encrypted ? '' : 'secondary'}`}
                                onClick={() => onSendToMetasolver(summary.text ?? '')}
                                title={summary.looks_encrypted ? 'Le texte ressemble à un message chiffré' : 'Ouvrir le MetaSolver sur ce texte'}>
                                <span className='codicon codicon-wand' /> MetaSolver
                            </button>
                        ) : undefined}
                        <button type='button' className='theia-button secondary' onClick={() => setShowHex(v => !v)}>
                            {showHex ? 'Masquer l’hexadécimal' : 'Hexadécimal'}
                        </button>
                    </div>
                    {summary.looks_encrypted ? (
                        <div className='geoapp-steg-workshop-hint'>Ce texte ressemble à un message chiffré : essayez le MetaSolver.</div>
                    ) : undefined}
                    {showHex ? <pre className='geoapp-steg-workshop-result geoapp-steg-extract-hex'>{summary.hex_dump}</pre> : undefined}
                </div>
            ) : undefined}
        </section>
    );
};

// ----------------------------------------------------------------------
// Onglet Comparer (lot 6)
// ----------------------------------------------------------------------

interface ComparePanelProps {
    backendBaseUrl: string;
    geocacheId: number;
    imageId: number;
    frameCount: number;
    frame: number;
    choice: CompareChoice | null;
    stats: CompareStats | null;
    error: string | null;
    view: WorkshopView;
    blink: { auto: boolean; showOther: boolean } | null;
    onChoose: (choice: CompareChoice | null) => void;
    onView: (params: WorkshopViewParams) => void;
    onToggleBlink: () => void;
    onZoomToBox: (box: CompareBox) => void;
}

const DIFF_GAINS = [1, 4, 16, 64, 255];

const DERIVATION_LABELS: Record<string, string> = { original: 'originale' };

const ComparePanel: React.FC<ComparePanelProps> = props => {
    const { backendBaseUrl, geocacheId, imageId, frameCount, frame, choice, stats, error, view, blink } = props;
    const [images, setImages] = React.useState<GalleryImageRef[] | null>(null);
    const [listError, setListError] = React.useState<string | null>(null);
    const [gain, setGain] = React.useState<number | undefined>(undefined);
    const [opacity, setOpacity] = React.useState(50);
    // Le curseur d'opacité ne recalcule la vue qu'une fois relâché un instant.
    const opacityTimerRef = React.useRef<number | undefined>(undefined);
    React.useEffect(() => () => window.clearTimeout(opacityTimerRef.current), []);

    React.useEffect(() => {
        let cancelled = false;
        fetch(`${backendBaseUrl}/api/geocaches/${geocacheId}/images`, { credentials: 'include' })
            .then(async res => {
                if (!res.ok) {
                    throw new Error(await readError(res));
                }
                return res.json() as Promise<any[]>;
            })
            .then(list => {
                if (cancelled) {
                    return;
                }
                setImages((Array.isArray(list) ? list : []).map(item => {
                    const url = typeof item.url === 'string' && item.url
                        ? (item.url.startsWith('http') ? item.url : `${backendBaseUrl}${item.url.startsWith('/') ? '' : '/'}${item.url}`)
                        : `${backendBaseUrl}/api/geocache-images/${item.id}/steg/render?t=original`;
                    return {
                        id: Number(item.id),
                        title: typeof item.title === 'string' ? item.title.trim() : '',
                        url,
                        derivationType: String(item.derivation_type || 'original'),
                    };
                }));
            })
            .catch(e => {
                if (!cancelled) {
                    setListError(String(e instanceof Error ? e.message : e));
                }
            });
        return () => { cancelled = true; };
    }, [backendBaseUrl, geocacheId]);

    // L'image ouverte n'est proposée que si elle a plusieurs frames (comparer ses frames entre elles).
    const candidates = (images ?? []).filter(img => img.id !== imageId || frameCount > 1);
    const ready = Boolean(choice && stats?.same_size);
    const t = isComparison(view.params) ? view.params.t : null;
    const otherFrames = stats?.other.frame_count ?? 1;
    const percent = (ratio: number): string => {
        const value = ratio * 100;
        return value < 0.1 ? '< 0,1' : value.toLocaleString('fr-FR', { maximumFractionDigits: value < 10 ? 1 : 0 });
    };

    const choose = (img: GalleryImageRef): void => {
        const self = img.id === imageId;
        props.onChoose({ image: img, frame: self ? (frame === 0 ? 1 : 0) : 0 });
    };

    return (
        <section className='geoapp-steg-compare'>
            <div className='geoapp-steg-workshop-hint'>
                Deux images de même taille, ou deux frames d'un GIF : leurs écarts révèlent ce qui a été modifié.
            </div>

            {listError ? <div className='geoapp-steg-workshop-error'>{listError}</div> : undefined}
            {!images && !listError ? (
                <div className='geoapp-steg-workshop-hint'><span className='codicon codicon-loading codicon-modifier-spin' /> Images de la géocache…</div>
            ) : undefined}
            {images && !candidates.length ? (
                <div className='geoapp-steg-workshop-hint'>Aucune autre image dans la galerie de cette géocache.</div>
            ) : undefined}
            {candidates.length ? (
                <div className='geoapp-steg-compare-list'>
                    {candidates.map(img => {
                        const self = img.id === imageId;
                        const name = self ? 'Cette image (autre frame)' : (img.title || `Image #${img.id}`);
                        const kind = DERIVATION_LABELS[img.derivationType] ?? 'dérivée';
                        return (
                            <button key={img.id} type='button'
                                className={`geoapp-steg-compare-item${choice?.image.id === img.id ? ' is-active' : ''}`}
                                onClick={() => choose(img)} title={name}>
                                <img src={img.url} alt='' loading='lazy' />
                                <span className='geoapp-steg-compare-name'>{name}</span>
                                <span className='geoapp-steg-compare-kind'>{self ? `${frameCount} frames` : kind}</span>
                            </button>
                        );
                    })}
                </div>
            ) : undefined}

            {choice ? (
                <div className='geoapp-steg-compare-choice'>
                    <div className='geoapp-steg-compare-choice-head'>
                        <strong>{choice.image.id === imageId ? 'Frames de cette image' : (choice.image.title || `Image #${choice.image.id}`)}</strong>
                        <button type='button' className='theia-button secondary' onClick={() => props.onChoose(null)} title='Ne plus comparer'>
                            <span className='codicon codicon-close' />
                        </button>
                    </div>
                    {otherFrames > 1 ? (
                        <label className='geoapp-steg-extract-field'>
                            <span>{choice.image.id === imageId ? `Comparer la frame ${frame + 1} avec la frame` : 'Frame de l’image comparée'}</span>
                            <select value={choice.frame} onChange={e => props.onChoose({ ...choice, frame: Number(e.target.value) })}>
                                {Array.from({ length: otherFrames }, (_, i) => (
                                    <option key={i} value={i} disabled={choice.image.id === imageId && i === frame}>{i + 1} / {otherFrames}</option>
                                ))}
                            </select>
                        </label>
                    ) : undefined}

                    {error ? <div className='geoapp-steg-workshop-error'>{error}</div> : undefined}
                    {!stats && !error ? (
                        <div className='geoapp-steg-workshop-hint'><span className='codicon codicon-loading codicon-modifier-spin' /> Comparaison…</div>
                    ) : undefined}
                    {stats && !stats.same_size ? (
                        <div className='geoapp-steg-colors-alerts'><span className='codicon codicon-warning' /> {stats.error}</div>
                    ) : undefined}
                    {stats?.same_size ? (
                        <div className='geoapp-steg-compare-stats'>
                            {stats.identical ? (
                                <div><span className='codicon codicon-check' /> Identiques pixel pour pixel.</div>
                            ) : (
                                <>
                                    <div>
                                        <strong>{formatCount(stats.differing_pixels ?? 0)}</strong> pixel{(stats.differing_pixels ?? 0) > 1 ? 's' : ''} diffère{(stats.differing_pixels ?? 0) > 1 ? 'nt' : ''}
                                        {' '}({percent(stats.differing_ratio ?? 0)} %) · écart maximal {stats.max_delta} niveau{(stats.max_delta ?? 0) > 1 ? 'x' : ''}
                                    </div>
                                    {stats.bbox ? (
                                        <div className='geoapp-steg-compare-box'>
                                            Zone : x {stats.bbox.x0}–{stats.bbox.x1 - 1}, y {stats.bbox.y0}–{stats.bbox.y1 - 1}
                                            <button type='button' className='theia-button secondary' onClick={() => props.onZoomToBox(stats.bbox as CompareBox)}
                                                title='Zoomer sur la zone où les images diffèrent'>
                                                <span className='codicon codicon-zoom-in' /> Zoomer
                                            </button>
                                        </div>
                                    ) : undefined}
                                </>
                            )}
                            {(stats.notes ?? []).map(note => <div key={note} className='geoapp-steg-workshop-hint'>{note}</div>)}
                        </div>
                    ) : undefined}

                    {ready ? (
                        <>
                            <div className='geoapp-steg-workshop-shortcuts'>
                                <button type='button' className={`theia-button secondary${t === 'xor' ? ' is-active' : ''}`}
                                    onClick={() => props.onView({ t: 'xor' })}
                                    title='OU exclusif des composantes : noir là où les images sont identiques'>
                                    XOR
                                </button>
                                <button type='button' className={`theia-button secondary${blink?.auto ? ' is-active' : ''}`}
                                    onClick={props.onToggleBlink} title='Alterner les deux images toutes les 500 ms (Espace : à la main)'>
                                    <span className={`codicon ${blink?.auto ? 'codicon-debug-pause' : 'codicon-play'}`} /> {blink?.auto ? 'Arrêter' : 'Clignoter'}
                                </button>
                            </div>
                            <div className='geoapp-steg-colors-amplify'>
                                <span>Différence</span>
                                <select value={gain === undefined ? 'auto' : String(gain)}
                                    onChange={e => {
                                        const next = e.target.value === 'auto' ? undefined : Number(e.target.value);
                                        setGain(next);
                                        props.onView({ t: 'diff', gain: next });
                                    }}
                                    title='Amplification des écarts'>
                                    <option value='auto'>gain automatique</option>
                                    {DIFF_GAINS.map(g => <option key={g} value={g}>{g === 255 ? 'tout écart en blanc' : `× ${g}`}</option>)}
                                </select>
                                <button type='button' className={`theia-button secondary${t === 'diff' ? ' is-active' : ''}`}
                                    onClick={() => props.onView({ t: 'diff', gain })}>
                                    Voir
                                </button>
                            </div>
                            <label className='geoapp-steg-colors-tolerance' title='Opacité de l’image comparée, posée par-dessus'>
                                Superposition {opacity} %
                                <input type='range' min={0} max={100} step={5} value={opacity}
                                    onChange={e => {
                                        const next = Number(e.target.value);
                                        setOpacity(next);
                                        window.clearTimeout(opacityTimerRef.current);
                                        opacityTimerRef.current = window.setTimeout(() => props.onView({ t: 'overlay', opacity: next }), 200);
                                    }} />
                            </label>
                        </>
                    ) : undefined}
                </div>
            ) : undefined}
        </section>
    );
};
