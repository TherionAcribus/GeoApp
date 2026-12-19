/**
 * Sélection géographique par carte : tracé rectangle / polygone / rayon
 * (mètres réels) sur une couche de croquis dédiée, puis ruban de résultats
 * sur les caches visibles. Purement local : aucune donnée source n'est
 * modifiée, rien n'est persisté, la caméra ne bouge pas.
 */
import * as React from 'react';
import Map from 'ol/Map';
import Feature from 'ol/Feature';
import { Coordinate } from 'ol/coordinate';
import { Geometry } from 'ol/geom';
import VectorLayer from 'ol/layer/Vector';
import VectorSource from 'ol/source/Vector';
import DoubleClickZoom from 'ol/interaction/DoubleClickZoom';
import { unByKey } from 'ol/Observable';
import { EventsKey } from 'ol/events';
import { Button } from 'geoapp-ui';
import type { MapGeocache } from './map-layer-manager';
import {
    AreaSelection,
    SelectionTool,
    buildSelection,
    describeSelection,
    formatSelectionRadius,
    selectInArea,
    SELECTION_RADIUS_DEFAULT,
    SELECTION_RADIUS_MAX,
    SELECTION_RADIUS_MIN
} from './map-selection';
import {
    DrawingState,
    SketchFeature,
    redrawSketch,
    renderCompleted,
    sketchStyles
} from './map-selection-layer';
import { useAnchoredPopover } from './map-explorer-tools';

export interface MapAreaSelectionResult {
    trigger: React.ReactNode;
    strip: React.ReactNode;
    /** Routage des clics de carte pendant le tracé (stable, muté à chaque rendu). */
    drawingRef: React.MutableRefObject<((point: Coordinate) => void) | undefined>;
    /** Un tracé de sélection est en cours (pour verrouiller d'autres outils). */
    drawing: boolean;
}

/**
 * Hook contrôleur : bouton « Sélection » + panneau d'outils, couche de croquis,
 * interactions clavier/souris et ruban de résultats. Les clics de carte sont
 * routés via `drawingRef` par le gestionnaire `click` existant de la vue.
 */
export function useMapAreaSelection(
    map: Map | null,
    visibleGeocaches: MapGeocache[],
    closeOverlays: () => void,
    onChangeListSelection?: (geocacheIds: number[], mode: 'toggle' | 'add' | 'remove' | 'clear') => void
): MapAreaSelectionResult {
    const [drawing, setDrawing] = React.useState<DrawingState | null>(null);
    const [selection, setSelection] = React.useState<AreaSelection | null>(null);
    const [radiusText, setRadiusText] = React.useState(String(SELECTION_RADIUS_DEFAULT));
    const [copyStatus, setCopyStatus] = React.useState<string>('');
    const [drawFeedback, setDrawFeedback] = React.useState<string>('');
    const drawingRef = React.useRef<((point: Coordinate) => void) | undefined>(undefined);
    const drawingStateRef = React.useRef<DrawingState | null>(null);
    const sketchSourceRef = React.useRef<VectorSource<SketchFeature> | null>(null);
    const hoverRef = React.useRef<Coordinate | undefined>(undefined);
    const selectionEpochRef = React.useRef(0);
    const buttonRef = React.useRef<HTMLButtonElement>(null);
    const panelRef = React.useRef<HTMLDivElement>(null);
    const panelId = React.useId();

    useAnchoredPopover(panelRef, buttonRef, 'button');

    const radius = Number(radiusText);
    const radiusValid = Number.isFinite(radius) && radius >= SELECTION_RADIUS_MIN && radius <= SELECTION_RADIUS_MAX;

    const matches = React.useMemo(
        () => (selection ? selectInArea(selection, visibleGeocaches) : []),
        [selection, visibleGeocaches]
    );

    React.useEffect(() => {
        drawingStateRef.current = drawing;
    }, [drawing]);

    // Toute évolution des correspondances (filtre, nouvelle sélection, tracé)
    // invalide un retour de copie déjà affiché ou en vol.
    React.useLayoutEffect(() => {
        selectionEpochRef.current++;
        setCopyStatus('');
    }, [matches, drawing]);

    const active = Boolean(drawing || selection);

    // Couche de croquis : une seule durée de vie, du début du tracé jusqu'à
    // l'effacement du résultat — jamais recréée entre les deux phases.
    React.useEffect(() => {
        if (!map || !active) {
            return;
        }
        const source = new VectorSource<Feature<Geometry>>();
        const layer = new VectorLayer({ source, style: sketchStyles, zIndex: 9 });
        map.addLayer(layer);
        sketchSourceRef.current = source;
        return () => {
            map.removeLayer(layer);
            sketchSourceRef.current = null;
        };
    }, [map, active]);

    // Rendu déclaratif : brouillon pendant le tracé, contour + anneaux ensuite.
    React.useEffect(() => {
        const source = sketchSourceRef.current;
        if (!source || !map) {
            return;
        }
        if (drawing) {
            redrawSketch(source, drawing, hoverRef.current);
        } else if (selection) {
            renderCompleted(source, selection, matches);
        }
    }, [map, drawing, selection, matches]);

    function instructionFor(state: DrawingState): string {
        switch (state.tool) {
            case 'rectangle':
                return state.points.length === 0
                    ? 'Rectangle · Premier coin'
                    : 'Rectangle · Coin opposé';
            case 'radius':
                return `Rayon ${formatSelectionRadius(state.radius)} · Choisir le centre`;
            default:
                return `Polygone · ${state.points.length} sommet${state.points.length > 1 ? 's' : ''}`;
        }
    }

    function keyboardHint(state: DrawingState): string {
        return `${instructionFor(state)} — flèches pour déplacer la carte, Entrée pour le centre, Échap pour annuler`;
    }

    // Interactions pendant le tracé : aperçu au pointermove (source directe,
    // pas de rerender React), clavier scopé à ce viewport, DoubleClickZoom
    // suspendu puis restauré.
    React.useEffect(() => {
        if (!map || !drawing) {
            return;
        }
        const viewport = map.getViewport();
        // Sauvegardé avant l'effet d'étiquetage (monté après) pour restaurer
        // les valeurs d'origine et non l'instruction du tracé.
        const previousTabIndex = viewport.tabIndex;
        const previousLabel = viewport.getAttribute('aria-label');
        const previousTitle = viewport.title;
        viewport.tabIndex = 0;
        viewport.classList.add('geoapp-map-view--drawing');
        viewport.focus({ preventScroll: true });

        const dblClickZoom = map.getInteractions().getArray()
            .find((i): i is DoubleClickZoom => i instanceof DoubleClickZoom);
        const dblWasActive = dblClickZoom?.getActive() ?? false;
        dblClickZoom?.setActive(false);

        const keys: EventsKey[] = [];
        keys.push(map.on('pointermove', evt => {
            hoverRef.current = evt.coordinate;
            const state = drawingStateRef.current;
            const source = sketchSourceRef.current;
            if (state && source) {
                redrawSketch(source, state, evt.coordinate);
            }
        }));
        // Un clic sur le canevas pendant le tracé redonne le focus au viewport
        // pour que les flèches/Entrée/Échap restent utilisables ; une fois le
        // tracé terminé (drawingRef relâché), le clic ne vole pas le focus.
        keys.push(map.on('click', () => {
            if (drawingRef.current) {
                viewport.focus({ preventScroll: true });
            }
        }));

        const onKeydown = (event: KeyboardEvent): void => {
            // Échap/clavier uniquement pour la carte qui a le focus, jamais
            // depuis un autre widget ni quand un popover est ouvert.
            if (!(event.target instanceof Node)
                || !viewport.closest('.geoapp-map-view')?.contains(event.target)
                || document.querySelector(':popover-open')) {
                return;
            }
            const state = drawingStateRef.current;
            if (!state) {
                return;
            }
            if (event.key === 'Escape') {
                event.stopPropagation();
                cancelDrawing();
                return;
            }
            // Flèches/Entrée uniquement quand le viewport lui-même a le focus :
            // un Entrée sur « Annuler » ou dans la recherche garde son rôle.
            if (event.target !== viewport) {
                return;
            }
            if (event.key === 'Enter') {
                event.preventDefault();
                event.stopPropagation();
                const center = map.getView().getCenter();
                if (center) {
                    drawingRef.current?.(center);
                }
                return;
            }
            const step = (map.getView().getResolution() ?? 1) * 64;
            const center = map.getView().getCenter();
            const delta: Record<string, Coordinate> = {
                ArrowLeft: [-step, 0],
                ArrowRight: [step, 0],
                ArrowUp: [0, step],
                ArrowDown: [0, -step]
            };
            if (event.key in delta && center) {
                event.preventDefault();
                event.stopPropagation();
                const [dx, dy] = delta[event.key];
                const next: Coordinate = [center[0] + dx, center[1] + dy];
                map.getView().setCenter(next);
                hoverRef.current = next;
                const source = sketchSourceRef.current;
                if (source) {
                    redrawSketch(source, state, next);
                }
            }
        };
        document.addEventListener('keydown', onKeydown, true);

        return () => {
            unByKey(keys);
            document.removeEventListener('keydown', onKeydown, true);
            dblClickZoom?.setActive(dblWasActive);
            viewport.tabIndex = previousTabIndex;
            viewport.classList.remove('geoapp-map-view--drawing');
            if (previousLabel === null) {
                viewport.removeAttribute('aria-label');
            } else {
                viewport.setAttribute('aria-label', previousLabel);
            }
            viewport.title = previousTitle;
        };
        // L'état est lu via refs : seul l'entrée/sortie de tracé et l'outil
        // réinstallent les écouteurs.
    }, [map, drawing?.tool, Boolean(drawing)]);

    // Étiquette clavier du viewport suivant l'étape du tracé — après l'effet
    // d'interaction pour que celui-ci sauvegarde les valeurs d'origine.
    React.useEffect(() => {
        const viewport = map?.getViewport();
        if (!viewport || !drawing) {
            return;
        }
        viewport.setAttribute('aria-label', keyboardHint(drawing));
        viewport.title = keyboardHint(drawing);
    }, [map, drawing]);

    const cancelDrawing = React.useCallback((): void => {
        setDrawing(null);
        setDrawFeedback('');
        drawingRef.current = undefined;
        // La sélection précédemment validée est conservée : l'effet de rendu
        // redessine son contour à la place du brouillon.
        buttonRef.current?.focus({ preventScroll: true });
    }, []);

    function complete(area: AreaSelection): void {
        setSelection(area);
        setDrawing(null);
        setDrawFeedback('');
        drawingRef.current = undefined;
        buttonRef.current?.focus({ preventScroll: true });
    }

    const finishPolygon = React.useCallback((): void => {
        const state = drawingStateRef.current;
        if (!state || state.tool !== 'polygon' || state.points.length < 3) {
            return;
        }
        const area = buildSelection('polygon', state.points, state.radius);
        if (!area) {
            setDrawFeedback('Aire nulle : sommets alignés, retirez un point.');
            return;
        }
        complete(area);
    }, []);

    const startDrawing = React.useCallback((tool: SelectionTool): void => {
        if (tool === 'radius' && !radiusValid) {
            return;
        }
        closeOverlays();
        setDrawFeedback('');
        setDrawing({ tool, points: [], radius: radiusValid ? radius : SELECTION_RADIUS_DEFAULT });
        // Fermeture explicite : quand le panneau se ferme (après le gestionnaire
        // partagé qui rend le focus au déclencheur), le viewport prend le focus
        // pour activer le clavier si le tracé est bien démarré.
        const panel = panelRef.current;
        const viewport = map?.getViewport();
        hoverRef.current = undefined;
        if (panel && viewport) {
            panel.addEventListener('toggle', () => {
                if (!panel.matches(':popover-open') && drawingRef.current) {
                    viewport.focus({ preventScroll: true });
                }
            }, { once: true });
            panel.hidePopover();
        }
    }, [closeOverlays, radiusValid, radius, map]);

    // Routage des clics pendant le tracé (muté à chaque rendu pour les points).
    drawingRef.current = drawing ? (point: Coordinate): void => {
        const state = drawingStateRef.current;
        if (!state) {
            return;
        }
        setDrawFeedback('');
        if (state.tool === 'radius') {
            const area = buildSelection('radius', [point], state.radius);
            if (area) {
                complete(area);
            } else {
                setDrawFeedback('Rayon invalide.');
            }
            return;
        }
        // Ignore un point dupliqué adjacent (double clic résiduel…).
        const last = state.points[state.points.length - 1];
        if (last && Math.abs(last[0] - point[0]) < 1e-9 && Math.abs(last[1] - point[1]) < 1e-9) {
            return;
        }
        if (state.tool === 'rectangle') {
            if (state.points.length === 0) {
                setDrawing({ ...state, points: [point] });
                return;
            }
            const area = buildSelection('rectangle', [state.points[0], point], state.radius);
            if (area) {
                complete(area);
            } else {
                // Coin opposé identique : on reste sur le premier coin.
                setDrawFeedback('Aire nulle : cliquez un coin opposé distinct.');
            }
            return;
        }
        // Polygone : fermeture si le clic retombe près du premier sommet (~6 px).
        if (state.points.length >= 3 && map) {
            const firstPixel = map.getPixelFromCoordinate(state.points[0]);
            const pixel = map.getPixelFromCoordinate(point);
            if (Math.hypot(firstPixel[0] - pixel[0], firstPixel[1] - pixel[1]) <= 6) {
                finishPolygon();
                return;
            }
        }
        setDrawing({ ...state, points: [...state.points, point] });
    } : undefined;

    const removeLastPoint = React.useCallback((): void => {
        setDrawing(current => (
            current && current.points.length > 0
                ? { ...current, points: current.points.slice(0, -1) }
                : current
        ));
    }, []);

    const clearSelection = React.useCallback((): void => {
        setSelection(null);
        buttonRef.current?.focus({ preventScroll: true });
    }, []);

    const copyCodes = React.useCallback(async (): Promise<void> => {
        const epoch = ++selectionEpochRef.current;
        const codes = [...new Set(matches.map(gc => gc.gc_code).filter((c): c is string => Boolean(c && c.trim())))];
        if (!codes.length) {
            return;
        }
        try {
            await navigator.clipboard.writeText(codes.join('\n'));
            if (epoch === selectionEpochRef.current) {
                setCopyStatus('Codes copiés');
            }
        } catch {
            if (epoch === selectionEpochRef.current) {
                setCopyStatus('Copie impossible');
            }
        }
    }, [matches]);

    const checkInTable = React.useCallback((): void => {
        const ids = matches.map(gc => gc.id).filter((id): id is number => typeof id === 'number');
        if (ids.length) {
            onChangeListSelection?.(ids, 'add');
        }
    }, [matches, onChangeListSelection]);

    const polygonValid = drawing?.tool === 'polygon' && drawing.points.length >= 3
        && Boolean(buildSelection('polygon', drawing.points, drawing.radius));

    const trigger = (
        <React.Fragment>
            <Button
                variant="ghost"
                ref={buttonRef}
                popoverTarget={panelId}
                aria-label="Sélection géographique"
                title="Sélection géographique"
            >
                <span aria-hidden="true" className="codicon codicon-selection" />
                <span className="geoapp-map-toolbar__label">Sélection</span>
                {selection && !drawing && (
                    <span className="geoapp-map-toolbar__counter">{matches.length}</span>
                )}
            </Button>
            <div
                id={panelId}
                popover="auto"
                ref={panelRef}
                className="geoapp-map-explorer geoapp-map-area-panel"
                role="group"
                aria-label="Sélection géographique"
            >
                <div className="geoapp-map-explorer__title">Sélection géographique</div>
                <div className="geoapp-map-explorer__scope">Caches visibles · hors voisines</div>
                <div className="geoapp-map-area-panel__tools" role="group" aria-label="Outils de sélection">
                    <Button variant="secondary" onClick={() => startDrawing('rectangle')} title="Tracer un rectangle en deux clics">
                        <span aria-hidden="true" className="geoapp-map-area-glyph geoapp-map-area-glyph--rect" />
                        Rectangle
                    </Button>
                    <Button variant="secondary" onClick={() => startDrawing('polygon')} title="Tracer un polygone sommet par sommet">
                        <span aria-hidden="true" className="geoapp-map-area-glyph geoapp-map-area-glyph--poly" />
                        Polygone
                    </Button>
                    <Button
                        variant="secondary"
                        onClick={() => startDrawing('radius')}
                        disabled={!radiusValid}
                        title="Sélectionner un disque centré au clic"
                    >
                        <span aria-hidden="true" className="geoapp-map-area-glyph geoapp-map-area-glyph--radius" />
                        Rayon
                    </Button>
                </div>
                <label className="geoapp-map-area-panel__radius">
                    <span>Rayon (m)</span>
                    <input
                        type="number"
                        className="geo-ui-field"
                        min={SELECTION_RADIUS_MIN}
                        max={SELECTION_RADIUS_MAX}
                        step="any"
                        value={radiusText}
                        onChange={e => setRadiusText(e.target.value)}
                    />
                </label>
                {!radiusValid && (
                    <div className="geoapp-map-area-panel__hint" role="status">
                        Rayon entre {SELECTION_RADIUS_MIN} et {SELECTION_RADIUS_MAX.toLocaleString('fr-FR')} m.
                    </div>
                )}
            </div>
        </React.Fragment>
    );

    const strip = (drawing || selection) ? (
        <div className="geoapp-map-area-strip" role="status">
            {drawing ? (
                <React.Fragment>
                    <span className="geoapp-map-area-strip__text" title={keyboardHint(drawing)}>
                        {instructionFor(drawing)}
                    </span>
                    {drawFeedback && <span className="geoapp-map-area-strip__error">{drawFeedback}</span>}
                    {drawing.tool === 'polygon' && (
                        <React.Fragment>
                            <Button
                                variant="ghost"
                                onClick={removeLastPoint}
                                disabled={drawing.points.length === 0}
                                aria-label="Retirer le dernier point"
                                title="Retirer le dernier point"
                            >
                                <span aria-hidden="true" className="codicon codicon-discard" />
                                <span className="geoapp-map-area-strip__btn-label">Retirer le dernier point</span>
                            </Button>
                            <Button
                                variant="ghost"
                                onClick={finishPolygon}
                                disabled={!polygonValid}
                                aria-label="Terminer le polygone"
                                title="Terminer le polygone"
                            >
                                <span aria-hidden="true" className="codicon codicon-check" />
                                <span className="geoapp-map-area-strip__btn-label">Terminer</span>
                            </Button>
                        </React.Fragment>
                    )}
                    <Button
                        variant="ghost"
                        onClick={cancelDrawing}
                        aria-label="Annuler le tracé"
                        title="Annuler le tracé"
                    >
                        <span aria-hidden="true" className="codicon codicon-close" />
                        <span className="geoapp-map-area-strip__btn-label">Annuler</span>
                    </Button>
                </React.Fragment>
            ) : selection ? (
                <React.Fragment>
                    <span className="geoapp-map-area-strip__text">
                        {describeSelection(selection)} · {matches.length === 0
                            ? 'Aucune géocache'
                            : `${matches.length} géocache${matches.length > 1 ? 's' : ''}`}
                    </span>
                    <Button
                        variant="ghost"
                        onClick={copyCodes}
                        disabled={!matches.some(gc => gc.gc_code && gc.gc_code.trim())}
                        aria-label="Copier les codes GC"
                        title="Copier les codes GC"
                    >
                        <span aria-hidden="true" className="codicon codicon-copy" />
                        <span className="geoapp-map-area-strip__btn-label">Copier les codes GC</span>
                    </Button>
                    {onChangeListSelection && (
                        <Button
                            variant="ghost"
                            onClick={checkInTable}
                            disabled={matches.length === 0}
                            aria-label="Cocher dans le tableau"
                            title="Cocher dans le tableau"
                        >
                            <span aria-hidden="true" className="codicon codicon-checklist" />
                            <span className="geoapp-map-area-strip__btn-label">Cocher dans le tableau</span>
                        </Button>
                    )}
                    <Button
                        variant="ghost"
                        onClick={clearSelection}
                        aria-label="Effacer la sélection"
                        title="Effacer la sélection"
                    >
                        <span aria-hidden="true" className="codicon codicon-clear-all" />
                        <span className="geoapp-map-area-strip__btn-label">Effacer</span>
                    </Button>
                    {copyStatus && <span className="geoapp-map-area-strip__status">{copyStatus}</span>}
                </React.Fragment>
            ) : null}
        </div>
    ) : null;

    return { trigger, strip, drawingRef, drawing: drawing !== null };
}

export type { AreaSelection, SelectionTool };
