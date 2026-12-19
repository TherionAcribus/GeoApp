/**
 * Atelier « Mesurer et construire » : déclencheur de barre d'outils, panneau
 * popover (éditeur + liste des constructions), collecte de points sur la
 * carte et couche de rendu dédiée. Tout est local à la carte ; la persistance
 * est explicite et facultative, par carte stable uniquement.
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
import { createEmpty, extend, isEmpty } from 'ol/extent';
import { Button } from 'geoapp-ui';
import type { Position } from '../coordinate-display';
import { formatPosition } from '../coordinate-display';
import type { MapGeocache } from './map-layer-manager';
import { lonLatToMapCoordinate, mapCoordinateToLonLat } from './map-utils';
import { mapDuration } from './map-motion';
import {
    GEOMETRY_TOOLS,
    GeometryResult,
    GeometrySpec,
    GeometryTool,
    requirements,
    solveGeometry
} from './map-geometry';
import type { Construction } from './map-geometry-layer';
import {
    constructionColor,
    constructionFeatures,
    renderWorkshop,
    renderGeometryPick,
    updatePickHover,
    WORLD_WIDTH
} from './map-geometry-layer';
import {
    coordinateText,
    GeometryDraft,
    GeometryEditor,
    GeometryResultView,
    checkDraft,
    newDraft
} from './map-geometry-editor';
import { useAnchoredPopover } from './map-explorer-tools';
import '../../../src/browser/map/map-geometry-workshop.css';

const POINT_LABELS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';

let constructionSeq = 0;
function nextId(): string {
    constructionSeq += 1;
    return `geom-${Date.now().toString(36)}-${constructionSeq}`;
}

const isVariableTool = (tool: GeometryTool): boolean => tool === 'distance' || tool === 'area';

/** Cases du brouillon conservées (non remplacées) pendant une collecte. */
function retained(d: GeometryDraft, s: PickState): number {
    return d.coords.length - s.slots.length;
}

interface PickState {
    /** Index du champ à remplacer (undefined = saisie continue). */
    index?: number;
    /** Cases du brouillon à remplir, dans l'ordre (continue = tous vides). */
    slots: number[];
    points: Position[];
}

export interface GeometryWorkshopResult {
    trigger: React.ReactNode;
    strip: React.ReactNode;
    pickRef: React.MutableRefObject<((point: Coordinate) => void) | undefined>;
    picking: boolean;
}

export interface GeometryWorkshopOptions {
    map: Map | null;
    mapId?: string;
    geocaches: MapGeocache[];
    selectionDrawing: boolean;
    onAddWaypoint?: (options: { gcCoords: string; title?: string; note?: string; autoSave?: boolean }) => void;
    closeOverlays: () => void;
    /** Persistance locale autorisée (cartes stables : zone, géocache, générale). */
    persistent: boolean;
}

/** Validation défensive d'un item relu depuis localStorage. */
function reviveConstruction(raw: unknown): Construction | undefined {
    if (typeof raw !== 'object' || raw === null) {
        return undefined;
    }
    const o = raw as Record<string, unknown>;
    if (typeof o.id !== 'string' || !o.id || typeof o.name !== 'string'
        || typeof o.spec !== 'object' || o.spec === null) {
        return undefined;
    }
    const spec = o.spec as Record<string, unknown>;
    if (typeof spec.tool !== 'string'
        || !Object.prototype.hasOwnProperty.call(GEOMETRY_TOOLS, spec.tool)
        || !Array.isArray(spec.points) || spec.points.length > 200
        || !Array.isArray(spec.distances) || !Array.isArray(spec.bearings)) {
        return undefined;
    }
    const points = spec.points as Array<{ lat?: unknown; lon?: unknown }>;
    if (!points.every(p => typeof p === 'object' && p !== null
        && typeof p.lat === 'number' && Number.isFinite(p.lat) && Math.abs(p.lat) <= 90
        && typeof p.lon === 'number' && Number.isFinite(p.lon) && Math.abs(p.lon) <= 180)) {
        return undefined;
    }
    if (!(spec.distances as unknown[]).every(d => typeof d === 'number' && Number.isFinite(d))
        || !(spec.bearings as unknown[]).every(b => typeof b === 'number' && Number.isFinite(b))) {
        return undefined;
    }
    const item: Construction = {
        id: o.id,
        name: o.name.slice(0, 120),
        visible: o.visible !== false,
        spec: {
            tool: spec.tool as GeometryTool,
            points: points.map(p => ({ lat: p.lat as number, lon: p.lon as number })),
            distances: spec.distances as number[],
            bearings: spec.bearings as number[]
        }
    };
    try {
        solveGeometry(item.spec); // Rejette ce qui ne se résout plus.
    } catch {
        return undefined;
    }
    return item;
}

export function useGeometryWorkshop(options: GeometryWorkshopOptions): GeometryWorkshopResult {
    const { map, mapId, geocaches, selectionDrawing, onAddWaypoint, closeOverlays, persistent } = options;
    const [items, setItems] = React.useState<Construction[]>([]);
    const [draft, setDraft] = React.useState<GeometryDraft>(newDraft);
    const [picking, setPicking] = React.useState<PickState | null>(null);
    const [view, setView] = React.useState<'editor' | 'list'>('editor');
    const [copyStatus, setCopyStatus] = React.useState('');
    const [storeStatus, setStoreStatus] = React.useState('');
    const pickRef = React.useRef<((point: Coordinate) => void) | undefined>(undefined);
    const pickingRef = React.useRef<PickState | null>(null);
    const draftRef = React.useRef<GeometryDraft>(draft);
    const sketchSourceRef = React.useRef<VectorSource<Feature<Geometry>> | null>(null);
    const buttonRef = React.useRef<HTMLButtonElement>(null);
    const panelRef = React.useRef<HTMLDivElement>(null);
    const panelId = React.useId();
    /** Horodatage des statuts : une copie en cours ne peut pas écraser un état plus récent. */
    const statusEpochRef = React.useRef(0);

    useAnchoredPopover(panelRef, buttonRef, 'select, .geoapp-geom-tab.is-active');

    React.useEffect(() => {
        draftRef.current = draft;
    }, [draft]);
    React.useEffect(() => {
        pickingRef.current = picking;
        if (!picking) {
            pickRef.current = undefined;
        }
    }, [picking]);

    // Toute évolution du contenu invalide les statuts affichés.
    React.useLayoutEffect(() => {
        statusEpochRef.current++;
        setCopyStatus('');
    }, [draft, items, view]);

    const canAddWaypoint = Boolean(onAddWaypoint);

    /** Résultats résolus par item (recalculés seulement quand items change). */
    const results = React.useMemo<(GeometryResult | undefined)[]>(
        () => items.map(it => {
            try {
                return solveGeometry(it.spec);
            } catch {
                return undefined;
            }
        }),
        [items]
    );

    const storageKey = persistent && mapId ? `geoapp.map.geometry.v1.${mapId}` : undefined;

    // ---- Couche dédiée ----------------------------------------------------
    const layerActive = picking !== null || items.some(i => i.visible);
    React.useEffect(() => {
        if (!map || !layerActive) {
            return;
        }
        const source = new VectorSource<Feature<Geometry>>();
        // Toutes les features portent leur propre style (casings inclus).
        const layer = new VectorLayer({ source, zIndex: 8 });
        map.addLayer(layer);
        sketchSourceRef.current = source;
        return () => {
            map.removeLayer(layer);
            sketchSourceRef.current = null;
        };
    }, [map, layerActive]);

    // Rendu déclaratif : constructions + croquis de collecte.
    React.useEffect(() => {
        const source = sketchSourceRef.current;
        if (!source) {
            return;
        }
        renderWorkshop(source, items, results);
        if (picking) {
            renderGeometryPick(source, picking.points);
        }
    }, [items, results, picking]);

    // ---- Collecte sur la carte --------------------------------------------
    function pickLabel(state: PickState): string {
        const tool = draftRef.current.tool;
        if (state.index !== undefined) {
            return `${GEOMETRY_TOOLS[tool]} · Point ${POINT_LABELS[state.index] ?? state.index + 1}`;
        }
        const slot = state.slots[state.points.length]
            ?? retained(draftRef.current, state) + state.points.length;
        return `${GEOMETRY_TOOLS[tool]} · Point ${POINT_LABELS[slot] ?? slot + 1}`;
    }

    /** Libellé du bouton de collecte continue (éditeur). */
    const continuousPickLabel = React.useMemo(() => {
        const d = draft;
        const hasEmpty = d.coords.some(c => !c.trim());
        return hasEmpty ? 'Placer sur la carte' : 'Replacer sur la carte';
    }, [draft]);

    const openPanel = React.useCallback((): void => {
        const panel = panelRef.current;
        if (!panel || panel.matches(':popover-open')) {
            return;
        }
        // Fin de collecte déclenchée par un clic carte : réouvrir en différé,
        // sinon ce même clic hors du popover le referme aussitôt (light dismiss).
        requestAnimationFrame(() => {
            if (panel.isConnected && !panel.matches(':popover-open')) {
                panel.showPopover();
            }
        });
    }, []);

    const finishPicking = React.useCallback((): void => {
        const state = pickingRef.current;
        pickRef.current = undefined;
        pickingRef.current = null;
        if (!state) {
            return;
        }
        const d = draftRef.current;
        const req = requirements(d.tool);
        const coords = d.coords.slice();
        if (state.index !== undefined) {
            // Remplacement d'un seul point.
            if (state.points.length) {
                coords[state.index] = coordinateText(state.points[0]);
            }
        } else {
            // Cases ciblées vidées d'abord : pas de reliquat quand on
            // remplace 4 points par 2.
            state.slots.forEach(slot => {
                coords[slot] = '';
            });
            // Saisie continue : remplit les cases ciblées puis prolonge.
            state.points.forEach((p, k) => {
                const slot = state.slots[k];
                if (slot !== undefined && slot < coords.length) {
                    coords[slot] = coordinateText(p);
                } else if (coords.length < req.max) {
                    coords.push(coordinateText(p));
                }
            });
            if (isVariableTool(d.tool)) {
                // Réordonne sans cases vides, en gardant le minimum requis.
                const kept = coords.filter(c => c.trim());
                while (kept.length < req.min) {
                    kept.push('');
                }
                coords.length = 0;
                coords.push(...kept.slice(0, req.max));
            }
        }
        setPicking(null);
        setDraft({ ...d, coords });
        openPanel();
    }, [openPanel]);

    const cancelPicking = React.useCallback((): void => {
        pickRef.current = undefined;
        pickingRef.current = null;
        setPicking(null);
        openPanel();
    }, [openPanel]);

    // Interactions pendant la collecte : focus viewport après fermeture du
    // panneau, aperçu de survol seul, clavier scopé, DoubleClickZoom suspendu.
    React.useEffect(() => {
        if (!map || !picking) {
            return;
        }
        const viewport = map.getViewport();
        const previousTabIndex = viewport.tabIndex;
        const previousLabel = viewport.getAttribute('aria-label');
        const previousTitle = viewport.title;
        viewport.tabIndex = 0;
        viewport.classList.add('geoapp-map-view--drawing');
        viewport.setAttribute('aria-label', `${pickLabel(picking)} — flèches pour déplacer la carte, Entrée pour le centre, Échap pour annuler`);

        const dblClickZoom = map.getInteractions().getArray()
            .find((i): i is DoubleClickZoom => i instanceof DoubleClickZoom);
        const dblWasActive = dblClickZoom?.getActive() ?? false;
        dblClickZoom?.setActive(false);

        const keys: EventsKey[] = [];
        keys.push(map.on('pointermove', evt => {
            const state = pickingRef.current;
            const source = sketchSourceRef.current;
            if (state && source) {
                const [lon, lat] = mapCoordinateToLonLat(evt.coordinate);
                updatePickHover(source, state.points, { lat, lon });
            }
        }));
        keys.push(map.on('click', () => {
            if (pickRef.current) {
                viewport.focus({ preventScroll: true });
            }
        }));

        const onKeydown = (event: KeyboardEvent): void => {
            if (!(event.target instanceof Node)
                || !viewport.closest('.geoapp-map-view')?.contains(event.target)
                || document.querySelector(':popover-open')) {
                return;
            }
            const state = pickingRef.current;
            if (!state) {
                return;
            }
            if (event.key === 'Escape') {
                event.stopPropagation();
                cancelPicking();
                return;
            }
            if (event.target !== viewport) {
                return;
            }
            if (event.key === 'Enter') {
                event.preventDefault();
                event.stopPropagation();
                const center = map.getView().getCenter();
                if (center) {
                    pickRef.current?.(center);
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
                const source = sketchSourceRef.current;
                if (source) {
                    const [lon, lat] = mapCoordinateToLonLat(next);
                    updatePickHover(source, state.points, { lat, lon });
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
    }, [map, picking !== null, cancelPicking]);

    const startPicking = React.useCallback((index?: number): void => {
        closeOverlays();
        const d = draftRef.current;
        // Cases à remplir : champs vides dans l'ordre ; si tout est rempli, la
        // collecte continue remplace depuis le premier point.
        const slots = index !== undefined
            ? [index]
            : (() => {
                const empty = d.coords.map((s, i) => (s.trim() ? -1 : i)).filter(i => i >= 0);
                return empty.length ? empty : d.coords.map((_, i) => i);
            })();
        const state: PickState = { index, slots, points: [] };
        pickingRef.current = state;
        setPicking(state);
        const panel = panelRef.current;
        const viewport = map?.getViewport();
        if (panel && viewport) {
            // Focus après la fermeture réelle (le gestionnaire toggle du hook
            // partagé s'exécute avant ce once, installé avant hidePopover).
            panel.addEventListener('toggle', () => {
                if (!panel.matches(':popover-open') && pickingRef.current) {
                    viewport.focus({ preventScroll: true });
                }
            }, { once: true });
            panel.hidePopover();
        } else {
            viewport?.focus({ preventScroll: true });
        }
    }, [closeOverlays, map]);

    const removePickedPoint = React.useCallback((): void => {
        setPicking(current => {
            if (!current || !current.points.length) {
                return current;
            }
            const next = { ...current, points: current.points.slice(0, -1) };
            pickingRef.current = next;
            return next;
        });
    }, []);

    // Routage des clics pendant la collecte.
    pickRef.current = picking ? (point: Coordinate): void => {
        const state = pickingRef.current;
        if (!state) {
            return;
        }
        const [lon, lat] = mapCoordinateToLonLat(point);
        const last = state.points[state.points.length - 1];
        if (last && Math.abs(last.lat - lat) < 1e-12 && Math.abs(last.lon - lon) < 1e-12) {
            return; // Doublon adjacent (double clic résiduel).
        }
        const variable = isVariableTool(draftRef.current.tool);
        const next = { ...state, points: [...state.points, { lat, lon }] };
        pickingRef.current = next;
        // Nombre fixe (ou remplacement) : fin automatique au quota de cases ;
        // variable : fin au maximum cumulé, sans tronquer les points récoltés.
        if (state.index !== undefined
            || (!variable && next.points.length >= state.slots.length)
            || (variable && retained(draftRef.current, next) + next.points.length
                >= requirements(draftRef.current.tool).max)) {
            finishPicking();
            return;
        }
        setPicking(next);
    } : undefined;

    // ---- Actions items -----------------------------------------------------
    const saveDraft = React.useCallback((): void => {
        const check = checkDraft(draftRef.current);
        if (!check.spec || !check.result) {
            return;
        }
        setStoreStatus('');
        const toolLabel = GEOMETRY_TOOLS[draft.tool];
        const name = draft.name.trim() || `${toolLabel} ${items.length + 1}`;
        if (draft.editingId) {
            setItems(current => current.map(it => it.id === draft.editingId
                ? { ...it, name, spec: check.spec! }
                : it));
        } else {
            setItems(current => [{ id: nextId(), name, visible: true, spec: check.spec! }, ...current]);
        }
        setDraft(newDraft());
        setView('list');
    }, [draft, items.length]);

    const toggleVisible = React.useCallback((id: string): void => {
        setStoreStatus('');
        setItems(current => current.map(it => it.id === id ? { ...it, visible: !it.visible } : it));
    }, []);

    const removeItem = React.useCallback((id: string): void => {
        setStoreStatus('');
        setItems(current => current.filter(it => it.id !== id));
        // L'item supprimé ne peut plus recevoir la prochaine « Mise à jour ».
        if (draftRef.current.editingId === id) {
            setDraft({ ...draftRef.current, editingId: undefined });
        }
    }, []);

    const editItem = React.useCallback((id: string): void => {
        setStoreStatus('');
        const it = items.find(c => c.id === id);
        if (!it) {
            return;
        }
        setDraft({
            tool: it.spec.tool,
            name: it.name,
            coords: it.spec.points.map(coordinateText),
            distances: it.spec.distances.map(String),
            bearings: it.spec.bearings.map(String),
            editingId: it.id
        });
        setView('editor');
    }, [items]);

    const cancelEdit = React.useCallback((): void => {
        setDraft(newDraft());
    }, []);

    const fitItem = React.useCallback((id: string): void => {
        const index = items.findIndex(c => c.id === id);
        const it = index >= 0 ? items[index] : undefined;
        if (!it || !it.visible || !map) {
            return;
        }
        // Emprise dérivée des features réelles, avec monde continu autour de
        // la première ancre (antiméridien).
        const extent = createEmpty();
        const refX = lonLatToMapCoordinate(it.spec.points[0].lon, it.spec.points[0].lat)[0];
        for (const f of constructionFeatures(it, index, results[index]!)) {
            const e = f.getGeometry()?.getExtent();
            if (!e) {
                continue;
            }
            const [l, b, r, t] = e;
            const dx = Math.round((refX - (l + r) / 2) / WORLD_WIDTH) * WORLD_WIDTH;
            extend(extent, [l + dx, b, r + dx, t]);
        }
        if (isEmpty(extent)) {
            return;
        }
        const size = map.getSize() ?? [320, 320];
        const pad = Math.max(16, Math.min(80, Math.floor(Math.min(...size) / 6)));
        map.getView().fit(extent, { padding: [pad, pad, pad, pad], maxZoom: 17, duration: mapDuration(400) });
        panelRef.current?.hidePopover(); // Laisse le résultat visible.
    }, [items, results, map]);

    // ---- Persistance explicite ---------------------------------------------
    const saveLocal = React.useCallback((): void => {
        if (!storageKey) {
            return;
        }
        if (items.length > 500) {
            setStoreStatus('Trop de constructions à enregistrer (500 max.)');
            return;
        }
        try {
            window.localStorage.setItem(storageKey, JSON.stringify(items));
            setStoreStatus(`${items.length} construction${items.length > 1 ? 's' : ''} enregistrée${items.length > 1 ? 's' : ''}`);
        } catch {
            setStoreStatus('Enregistrement impossible (stockage indisponible)');
        }
    }, [storageKey, items]);

    const restoreLocal = React.useCallback((): void => {
        if (!storageKey) {
            return;
        }
        try {
            const raw = window.localStorage.getItem(storageKey);
            if (!raw) {
                setStoreStatus('Aucune construction enregistrée');
                return;
            }
            const parsed: unknown = JSON.parse(raw);
            if (!Array.isArray(parsed) || parsed.length > 500) {
                setStoreStatus('Enregistrement illisible');
                return;
            }
            const seen = new Set<string>();
            const revived = parsed
                .map(reviveConstruction)
                .filter((c): c is Construction => Boolean(c) && !seen.has(c!.id) && Boolean(seen.add(c!.id)));
            if (!revived.length) {
                setStoreStatus('Enregistrement illisible');
                return;
            }
            // Fusion par id : le travail en cours est conservé, seuls les
            // identifiants absents sont ajoutés (comptage synchrone).
            const known = new Set(items.map(i => i.id));
            const added = revived.filter(r => !known.has(r.id));
            const addedCount = added.length;
            if (addedCount) {
                setItems([...added, ...items]);
            }
            setStoreStatus(addedCount > 0
                ? `${addedCount} construction${addedCount > 1 ? 's' : ''} relue${addedCount > 1 ? 's' : ''}`
                : 'Tout est déjà présent');
        } catch {
            setStoreStatus('Enregistrement illisible');
        }
    }, [storageKey, items]);

    // ---- Copie / waypoint ---------------------------------------------------
    const copyPosition = React.useCallback(async (p: Position): Promise<void> => {
        const epoch = ++statusEpochRef.current;
        try {
            await navigator.clipboard.writeText(formatPosition(p, 'dmm'));
            if (epoch === statusEpochRef.current) {
                setCopyStatus('Copié');
            }
        } catch {
            if (epoch === statusEpochRef.current) {
                setCopyStatus('Copie impossible');
            }
        }
    }, []);

    const waypointFor = React.useCallback((p: Position, label: string): void => {
        if (!onAddWaypoint) {
            return;
        }
        onAddWaypoint({
            gcCoords: formatPosition(p, 'dmm'),
            title: label,
            note: `Position issue de l'atelier « ${label} »`,
            autoSave: false
        });
        panelRef.current?.hidePopover();
    }, [onAddWaypoint]);

    // ---- Rendu ---------------------------------------------------------------
    const trigger = (
        <React.Fragment>
            <Button
                variant="ghost"
                ref={buttonRef}
                popoverTarget={panelId}
                aria-label="Mesurer et construire"
                title="Mesurer et construire"
                disabled={selectionDrawing || picking !== null}
            >
                <span aria-hidden="true" className="codicon codicon-tools" />
                <span className="geoapp-map-toolbar__label">Mesurer</span>
                {items.length > 0 && (
                    <span className="geoapp-map-toolbar__counter">{items.length}</span>
                )}
            </Button>
            <div
                id={panelId}
                popover="auto"
                ref={panelRef}
                className="geoapp-map-explorer geoapp-geom-panel"
                role="group"
                aria-label="Mesurer et construire"
            >
                <div className="geoapp-geom-panel__head">
                    <div className="geoapp-map-explorer__title">Mesurer et construire</div>
                    <Button
                        variant="ghost"
                        className="geoapp-geom-iconbtn"
                        onClick={() => panelRef.current?.hidePopover()}
                        aria-label="Fermer l'atelier"
                        title="Fermer"
                    >
                        <span aria-hidden="true" className="codicon codicon-close" />
                    </Button>
                </div>
                <div className="geoapp-geom-tabs" role="group" aria-label="Vue de l’atelier">
                    <button
                        type="button"
                        aria-pressed={view === 'editor'}
                        className={`geoapp-geom-tab${view === 'editor' ? ' is-active' : ''}`}
                        onClick={() => setView('editor')}
                    >
                        {draft.editingId ? 'Modifier' : 'Nouvelle'}
                    </button>
                    <button
                        type="button"
                        aria-pressed={view === 'list'}
                        className={`geoapp-geom-tab${view === 'list' ? ' is-active' : ''}`}
                        onClick={() => setView('list')}
                    >
                        Constructions{items.length ? ` (${items.length})` : ''}
                    </button>
                </div>
                {view === 'editor' ? (
                    <GeometryEditor
                        draft={draft}
                        onDraftChange={setDraft}
                        onSave={saveDraft}
                        onCancelEdit={cancelEdit}
                        onPick={startPicking}
                        pickLabel={continuousPickLabel}
                        geocaches={geocaches}
                        items={items}
                        results={results}
                        canAddWaypoint={canAddWaypoint}
                        onWaypoint={waypointFor}
                        onCopy={copyPosition}
                        copyStatus={copyStatus}
                    />
                ) : (
                    <div className="geoapp-geom-list">
                        {items.length === 0 && (
                            <p className="geoapp-geom-hint">Aucune construction. Créez-en une dans « Nouvelle ».</p>
                        )}
                        {items.map((it, i) => {
                            const result = results[i];
                            const toolLabel = GEOMETRY_TOOLS[it.spec.tool];
                            const nameShowsTool = it.name.toLowerCase().startsWith(toolLabel.toLowerCase());
                            return (
                                <div className="geoapp-geom-item" key={it.id}>
                                    <div className="geoapp-geom-item__head">
                                        <span
                                            className="geoapp-geom-item__ref"
                                            style={{ borderColor: constructionColor(i) }}
                                        >
                                            {i + 1}
                                        </span>
                                        <span className="geoapp-geom-item__name" title={it.name}>
                                            {it.name}
                                            {!nameShowsTool && (
                                                <span className="geoapp-geom-item__tool"> · {toolLabel}</span>
                                            )}
                                        </span>
                                        <Button
                                            variant="ghost"
                                            className="geoapp-geom-iconbtn"
                                            aria-pressed={it.visible}
                                            onClick={() => toggleVisible(it.id)}
                                            aria-label={it.visible ? `Masquer ${it.name}` : `Afficher ${it.name}`}
                                            title={it.visible ? 'Masquer' : 'Afficher'}
                                        >
                                            <span aria-hidden="true" className={`codicon codicon-eye${it.visible ? '' : '-closed'}`} />
                                        </Button>
                                        <Button
                                            variant="ghost"
                                            className="geoapp-geom-iconbtn"
                                            onClick={() => fitItem(it.id)}
                                            disabled={!it.visible}
                                            aria-label={`Cadrer ${it.name}`}
                                            title="Cadrer"
                                        >
                                            <span aria-hidden="true" className="codicon codicon-zoom-in" />
                                        </Button>
                                        <Button
                                            variant="ghost"
                                            className="geoapp-geom-iconbtn"
                                            onClick={() => editItem(it.id)}
                                            aria-label={`Modifier ${it.name}`}
                                            title="Modifier"
                                        >
                                            <span aria-hidden="true" className="codicon codicon-edit" />
                                        </Button>
                                        <Button
                                            variant="ghost"
                                            className="geoapp-geom-iconbtn"
                                            onClick={() => removeItem(it.id)}
                                            aria-label={`Supprimer ${it.name}`}
                                            title="Supprimer"
                                        >
                                            <span aria-hidden="true" className="codicon codicon-trash" />
                                        </Button>
                                    </div>
                                    {result && (
                                        <div className="geoapp-geom-item__result">
                                            <GeometryResultView
                                                spec={it.spec}
                                                result={result}
                                                canAddWaypoint={canAddWaypoint}
                                                onWaypoint={waypointFor}
                                                onCopy={copyPosition}
                                                baseLabel={it.name}
                                            />
                                        </div>
                                    )}
                                </div>
                            );
                        })}
                        {persistent && (
                            <div className="geoapp-geom-actions">
                                <Button variant="ghost" onClick={saveLocal} disabled={items.length === 0}>Enregistrer localement</Button>
                                <Button variant="ghost" onClick={restoreLocal}>Reprendre</Button>
                            </div>
                        )}
                        {storeStatus && <div className="geoapp-geom-status" role="status">{storeStatus}</div>}
                        {copyStatus && <div className="geoapp-geom-status" role="status">{copyStatus}</div>}
                    </div>
                )}
            </div>
        </React.Fragment>
    );

    const strip = picking ? (
        <div className="geoapp-map-area-strip" role="status">
            <span className="geoapp-map-area-strip__text">
                {pickLabel(picking)}{picking.points.length ? ` · ${picking.points.length} point(s)` : ''}
            </span>
            <Button
                variant="ghost"
                onClick={removePickedPoint}
                disabled={picking.points.length === 0}
                aria-label="Retirer le dernier point"
                title="Retirer le dernier point"
            >
                <span aria-hidden="true" className="codicon codicon-discard" />
                <span className="geoapp-map-area-strip__btn-label">Retirer le dernier point</span>
            </Button>
            {isVariableTool(draft.tool) && picking.index === undefined && (
                <Button
                    variant="ghost"
                    onClick={finishPicking}
                    disabled={!picking.points.length
                        || retained(draft, picking) + picking.points.length < requirements(draft.tool).min}
                    aria-label="Terminer la collecte"
                    title="Terminer la collecte"
                >
                    <span aria-hidden="true" className="codicon codicon-check" />
                    <span className="geoapp-map-area-strip__btn-label">Terminer</span>
                </Button>
            )}
            <Button
                variant="ghost"
                onClick={cancelPicking}
                aria-label="Annuler la collecte"
                title="Annuler la collecte"
            >
                <span aria-hidden="true" className="codicon codicon-close" />
                <span className="geoapp-map-area-strip__btn-label">Annuler</span>
            </Button>
        </div>
    ) : null;

    return { trigger, strip, pickRef, picking: picking !== null };
}
