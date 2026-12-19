import * as React from 'react';
import Map from 'ol/Map';
import View from 'ol/View';
import { defaults as defaultControls, ScaleLine, FullScreen } from 'ol/control';
import { defaults as defaultInteractions } from 'ol/interaction';
import Overlay from 'ol/Overlay';
import Feature from 'ol/Feature';
import { Geometry, Point } from 'ol/geom';
import { mapDuration } from './map-motion';
import 'ol/ol.css';
import '../../../src/browser/map/map-widget.css';
import { MapLayerManager, MapGeocache, MapLabelMode, ClusteringMode } from './map-layer-manager';
import { MapService, DetectedCoordinateHighlight, FormulaSolverPreviewOverlay } from './map-service';
import { lonLatToMapCoordinate, calculateExtent, mapCoordinateToLonLat, formatGeocachingCoordinates } from './map-utils';
import { fromLonLat } from 'ol/proj';
import { GeocacheFeatureProperties, GROUP_HIGHLIGHT_COLORS } from './map-geocache-style-sprite';
import { FoundGeocacheDisplayMode } from './map-geocache-style-sprite';
import { ContextMenu, ContextMenuItem } from '../context-menu';
import { unByKey } from 'ol/Observable';
import { MapPopup } from './map-popup';
import { EMPTY_MAP_FILTER, MapFilter, clusterDistanceForZoom, isEmptyMapFilter, matchesMapFilter } from './map-exploration';
import {
    MapMenuDeps,
    MenuFeatureProperties,
    buildWaypointMenuItems,
    buildDetectedCoordinateMenuItems,
    buildGeocacheMenuItems,
    buildCoordinatesMenuItems,
    requestListSelection
} from './map-context-menu-builders';
import { MapToolbar } from './map-toolbar';
import { useMapAreaSelection } from './map-area-selection';
import { useGeometryWorkshop } from './map-geometry-workshop';
import type { MapPresentation } from './map-placement';
import type { ImportAroundCenter } from '../import-around-dialog';
import {
    GeocodingConfig,
    GeocodingProviderId,
    GeocodingResult,
    MapSearchTarget
} from './map-geocoding';

export interface MapViewPreferences {
    defaultProvider: string;
    defaultZoom: number;
    geocacheIconScale: number;
    foundGeocacheDisplayMode: FoundGeocacheDisplayMode;
    showExclusionZones: boolean;
    showNearbyGeocaches: boolean;
    clusteringMode: ClusteringMode;
    clusteringThreshold: number;
    thunderforestApiKey: string;
    geocodingProvider: GeocodingProviderId;
    geoapifyApiKey: string;
    geocodingAutoFallback: boolean;
}

export type MapNotifyKind = 'info' | 'warn' | 'error';

export interface MapViewProps {
    mapId?: string;
    mapService: MapService;
    /**
     * Type de carte (contexte du widget). Détermine la réaction aux événements
     * globaux du `MapService` (highlights de plugins, overlay Formula Solver,
     * sélection sans `mapId`) : les cartes de travail (`general`, `custom`,
     * `batch`) y répondent toujours ; les cartes `zone`/`geocache` seulement si
     * la géocache ciblée y est affichée ; les cartes `friends`/`gps-visits`
     * jamais (elles pilotent leur propre contenu).
     */
    mapContextType?: 'zone' | 'geocache' | 'general' | 'custom' | 'friends' | 'gps-visits' | 'batch';
    geocaches: MapGeocache[];  // ✅ Données propres à cette carte
    /** Géocaches cochées dans la liste : anneau noir + pulsation à la sélection. */
    selectedGeocacheIds?: number[];
    /**
     * Modifie la sélection du tableau depuis la carte (Ctrl+clic, menu contextuel).
     * Absent sur les cartes sans tableau associé : les entrées de menu correspondantes
     * ne sont alors pas proposées.
     */
    onChangeListSelection?: (geocacheIds: number[], mode: 'toggle' | 'add' | 'remove' | 'clear') => void;
    onMapReady?: (map: Map) => void;
    onLoadNearbyGeocaches?: (geocacheId: number, radiusKm: number) => Promise<MapGeocache[]>;
    onAddWaypoint?: (options: { gcCoords: string; title?: string; note?: string; autoSave?: boolean }) => void;  // ✅ Callback pour ajouter un waypoint (carte géocache)
    onAddWaypointFromDetected?: (geocacheId: number, options: { gcCoords: string; title?: string; note?: string; autoSave?: boolean }) => void;  // ✅ Callback pour ajouter un waypoint depuis une coordonnée détectée (carte batch)
    onDeleteWaypoint?: (waypointId: number) => void;  // ✅ Callback pour supprimer un waypoint
    onSetWaypointAsCorrectedCoords?: (waypointId: number) => void;  // ✅ Callback pour définir comme coordonnées corrigées
    onSetDetectedAsCorrectedCoords?: (geocacheId: number, gcCoords: string) => void;  // ✅ Callback pour corriger les coordonnées d'une géocache depuis une coordonnée détectée
    onOpenGeocacheDetails?: (geocacheId: number, geocacheName: string) => void;  // ✅ Callback pour ouvrir les détails d'une géocache
    onImportAround?: (center: ImportAroundCenter) => void;  // ✅ Callback pour importer des géocaches autour d'un point/d'une cache
    preferences?: MapViewPreferences;
    onPreferenceChange?: (key: string, value: unknown) => void;
    onNotify?: (kind: MapNotifyKind, message: string) => void;
    /** Tracés à dessiner sous les géocaches (carte des visites GPS) : lignes de [lat, lon]. */
    trackLines?: Array<Array<[number, number]>>;
    /** Présentation du conteneur (zone, agrandissement, déplacement) pour la barre d'outils. */
    presentation?: MapPresentation;
    /** Cible de recherche externe (palette) : marqueur + zoom, sans recréer la carte. */
    searchTarget?: MapSearchTarget;
}

/**
 * Composant React qui affiche la carte OpenLayers
 */
export const MapView: React.FC<MapViewProps> = ({
    mapId,
    mapService,
    mapContextType,
    geocaches,
    selectedGeocacheIds,
    onChangeListSelection,
    onMapReady,
    onLoadNearbyGeocaches,
    onAddWaypoint,
    onAddWaypointFromDetected,
    onDeleteWaypoint,
    onSetWaypointAsCorrectedCoords,
    onSetDetectedAsCorrectedCoords,
    onOpenGeocacheDetails,
    onImportAround,
    preferences,
    onPreferenceChange,
    onNotify,
    trackLines,
    presentation,
    searchTarget
}) => {
    const mapRef = React.useRef<HTMLDivElement>(null);
    const popupRef = React.useRef<HTMLDivElement>(null);
    const mapInstanceRef = React.useRef<any>(null);
    const layerManagerRef = React.useRef<MapLayerManager | null>(null);
    const overlayRef = React.useRef<Overlay | null>(null);
    const geocachesRef = React.useRef<MapGeocache[]>(geocaches);
    const onImportAroundRef = React.useRef<MapViewProps['onImportAround']>(onImportAround);
    // Les gestionnaires de clic / menu contextuel sont installés une seule fois à
    // l'initialisation de la carte : ils lisent la sélection et le callback via des
    // refs pour ne pas capturer des valeurs périmées.
    const onChangeListSelectionRef = React.useRef<MapViewProps['onChangeListSelection']>(onChangeListSelection);
    const selectedGeocacheIdsRef = React.useRef<Set<number>>(new Set());
    /**
     * Cercles de regroupement posés depuis le menu contextuel (id de géocache →
     * couleur). Purement visuel et local à la carte : rien n'est persisté.
     */
    const [groupHighlights, setGroupHighlights] = React.useState<ReadonlyMap<number, string>>(() => new globalThis.Map());
    const groupHighlightsRef = React.useRef<ReadonlyMap<number, string>>(groupHighlights);
    const fittedGeocacheKeyRef = React.useRef<string | null>(null);
    const [isInitialized, setIsInitialized] = React.useState(false);
    const initialZoomRef = React.useRef(preferences?.defaultZoom ?? 6);
    const previousDefaultZoomRef = React.useRef(preferences?.defaultZoom ?? 6);
    const [currentProvider, setCurrentProvider] = React.useState(preferences?.defaultProvider ?? 'osm');
    const [geocacheIconScale, setGeocacheIconScale] = React.useState(preferences?.geocacheIconScale ?? 0.75);
    const [foundGeocacheDisplayMode, setFoundGeocacheDisplayMode] = React.useState<FoundGeocacheDisplayMode>(preferences?.foundGeocacheDisplayMode ?? 'transparent');
    const [popupData, setPopupData] = React.useState<GeocacheFeatureProperties | null>(null);
    const [contextMenu, setContextMenu] = React.useState<{ items: ContextMenuItem[]; x: number; y: number } | null>(null);
    const [showNearbyGeocaches, setShowNearbyGeocaches] = React.useState(preferences?.showNearbyGeocaches ?? false);
    const [showExclusionZones, setShowExclusionZones] = React.useState(preferences?.showExclusionZones ?? false);
    const [labelMode, setLabelMode] = React.useState<MapLabelMode>('none');
    const [clusteringMode, setClusteringMode] = React.useState<ClusteringMode>(preferences?.clusteringMode ?? 'auto');
    const [selectedGeocacheId, setSelectedGeocacheId] = React.useState<number | null>(null);
    const [nearbyGeocaches, setNearbyGeocaches] = React.useState<MapGeocache[]>([]);
    const [nearbyLoading, setNearbyLoading] = React.useState(false);
    /** Filtre d'exploration propre à cette carte (recherche, type, état). */
    const [filter, setFilter] = React.useState<MapFilter>(EMPTY_MAP_FILTER);


    const notify = React.useCallback((kind: MapNotifyKind, message: string): void => {
        if (onNotify) {
            onNotify(kind, message);
        } else {
            // Repli minimal si aucun canal de notification n'est fourni.
            console[kind === 'error' ? 'error' : 'warn'](`[MapView] ${message}`);
        }
    }, [onNotify]);

    /**
     * Cloisonnement des événements globaux du `MapService` (sans cible explicite) :
     * une carte de travail (`general`, `custom`, `batch`) y répond toujours ; une
     * carte `zone`/`geocache` seulement si la géocache ciblée y est affichée ;
     * une carte spécialisée (`friends`, `gps-visits`) jamais — elle pilote son
     * propre contenu. Sans id ni code de géocache, seules les cartes de travail
     * réagissent.
     */
    const acceptsExternalEvent = React.useCallback((geocacheId?: number, gcCode?: string): boolean => {
        switch (mapContextType) {
            case 'zone':
            case 'geocache': {
                if (geocacheId === undefined && !gcCode) {
                    return false;
                }
                return geocachesRef.current.some(gc =>
                    (geocacheId !== undefined && gc.id === geocacheId)
                    || (gcCode !== undefined && gc.gc_code === gcCode));
            }
            case 'friends':
            case 'gps-visits':
                return false;
            default:
                // general, custom, batch, ou type non renseigné : cartes de travail.
                return true;
        }
    }, [mapContextType]);

    const geocodingConfig = React.useMemo<GeocodingConfig>(() => ({
        provider: preferences?.geocodingProvider ?? 'photon',
        geoapifyApiKey: preferences?.geoapifyApiKey ?? '',
        autoFallback: preferences?.geocodingAutoFallback ?? true,
        lang: typeof navigator !== 'undefined' ? navigator.language : 'fr'
    }), [preferences?.geocodingProvider, preferences?.geoapifyApiKey, preferences?.geocodingAutoFallback]);

    const goToSearchResult = React.useCallback((result: MapSearchTarget): void => {
        const view = mapInstanceRef.current?.getView();
        if (!view) {
            return;
        }

        layerManagerRef.current?.showSearchResult(result.longitude, result.latitude, result.label, result.comparison, result.additional);

        if (result.bbox) {
            const [minLon, minLat, maxLon, maxLat] = result.bbox;
            const extent = calculateExtent([
                lonLatToMapCoordinate(minLon, minLat),
                lonLatToMapCoordinate(maxLon, maxLat)
            ]);
            if (extent) {
                const size = mapInstanceRef.current?.getSize() ?? [320, 320];
                const pad = result.comparison || result.additional?.length
                    ? Math.max(0, Math.min(80, Math.floor(Math.min(...size) / 4)))
                    : 80;
                view.fit(extent, { padding: [pad, pad, pad, pad], maxZoom: 17, duration: mapDuration(400) });
                return;
            }
        }

        view.animate({
            center: lonLatToMapCoordinate(result.longitude, result.latitude),
            zoom: Math.max(view.getZoom() ?? 12, 15),
            duration: mapDuration(400)
        });
    }, []);

    const clearSearchResultMarker = React.useCallback((): void => {
        layerManagerRef.current?.clearSearchResult();
    }, []);


    const openGeocacheDetails = React.useCallback((geocacheId: number, geocacheName?: string, gcCode?: string): void => {
        if (!onOpenGeocacheDetails) {
            return;
        }

        onOpenGeocacheDetails(geocacheId, geocacheName || gcCode || 'Cache inconnue');
    }, [onOpenGeocacheDetails]);

    // Les gestionnaires de clic / menu contextuel sont installés une seule fois à
    // l'initialisation de la carte : ils lisent ces callbacks via une ref mise à
    // jour à chaque rendu pour ne jamais capturer de version périmée.
    const callbacksRef = React.useRef({
        onAddWaypoint,
        onAddWaypointFromDetected,
        onDeleteWaypoint,
        onSetWaypointAsCorrectedCoords,
        onSetDetectedAsCorrectedCoords,
        openGeocacheDetails,
        notify
    });
    React.useEffect(() => {
        callbacksRef.current = {
            onAddWaypoint,
            onAddWaypointFromDetected,
            onDeleteWaypoint,
            onSetWaypointAsCorrectedCoords,
            onSetDetectedAsCorrectedCoords,
            openGeocacheDetails,
            notify
        };
    });

    React.useEffect(() => {
        geocachesRef.current = geocaches;
    }, [geocaches]);

    // Le menu contextuel est construit dans un effet monté une seule fois : on lit
    // le callback d'import via une ref pour toujours utiliser la version courante.
    React.useEffect(() => {
        onImportAroundRef.current = onImportAround;
    }, [onImportAround]);

    React.useEffect(() => {
        onChangeListSelectionRef.current = onChangeListSelection;
    }, [onChangeListSelection]);

    React.useEffect(() => {
        selectedGeocacheIdsRef.current = new Set(selectedGeocacheIds ?? []);
    }, [selectedGeocacheIds]);

    React.useEffect(() => {
        groupHighlightsRef.current = groupHighlights;
    }, [groupHighlights]);

    /**
     * Caches réellement dessinées : filtre local + masquage des trouvées quand
     * l'affichage est réglé sur « Masquées ». Chemin rapide : sans filtre actif
     * ni masquage, on réutilise la liste d'origine (même référence → les effets
     * en aval ne retournent rien).
     */
    const visibleGeocaches = React.useMemo(() => {
        const hideFound = foundGeocacheDisplayMode === 'hidden';
        if (!hideFound && isEmptyMapFilter(filter)) {
            return geocaches;
        }
        return geocaches.filter(gc =>
            (!hideFound || gc.found !== true) && matchesMapFilter(gc, filter));
    }, [geocaches, filter, foundGeocacheDisplayMode]);

    // Sélection géographique facultative, locale à cette carte : tracé rectangle/
    // polygone/rayon sur les caches visibles ; « Cocher dans le tableau » n'est
    // proposé que pour une carte de zone reliée à son tableau.
    const area = useMapAreaSelection(
        isInitialized ? mapInstanceRef.current : null,
        visibleGeocaches,
        () => {
            setContextMenu(null);
            setPopupData(null);
            overlayRef.current?.setPosition(undefined);
        },
        mapContextType === 'zone' ? onChangeListSelection : undefined
    );

    // Atelier « Mesurer et construire » : constructions locales optionnelles,
    // collecte de points routée avant les clics de sélection. Persistance
    // locale uniquement sur les cartes stables.
    const workshop = useGeometryWorkshop({
        map: isInitialized ? mapInstanceRef.current : null,
        mapId,
        geocaches: visibleGeocaches,
        selectionDrawing: area.drawing,
        onAddWaypoint,
        closeOverlays: () => {
            setContextMenu(null);
            setPopupData(null);
            overlayRef.current?.setPosition(undefined);
        },
        persistent: mapContextType === 'zone' || mapContextType === 'geocache' || mapContextType === 'general'
    });

    React.useEffect(() => {
        if (layerManagerRef.current) {
            layerManagerRef.current.setLabelMode(labelMode);
        }
    }, [labelMode, isInitialized]);

    React.useEffect(() => {
        if (layerManagerRef.current) {
            layerManagerRef.current.setGeocacheIconScale(geocacheIconScale);
        }
    }, [geocacheIconScale, isInitialized]);

    React.useEffect(() => {
        if (layerManagerRef.current) {
            layerManagerRef.current.setFoundGeocacheDisplayMode(foundGeocacheDisplayMode);
        }
    }, [foundGeocacheDisplayMode, isInitialized]);

    React.useEffect(() => {
        if (layerManagerRef.current) {
            layerManagerRef.current.setClusteringMode(clusteringMode);
        }
    }, [clusteringMode, isInitialized]);

    React.useEffect(() => {
        if (!preferences) {
            return;
        }
        setCurrentProvider(preferences.defaultProvider);
        setGeocacheIconScale(preferences.geocacheIconScale);
        setFoundGeocacheDisplayMode(preferences.foundGeocacheDisplayMode);
        setShowNearbyGeocaches(preferences.showNearbyGeocaches);
        setShowExclusionZones(preferences.showExclusionZones);
        setClusteringMode(preferences.clusteringMode);

        if (mapInstanceRef.current && previousDefaultZoomRef.current !== preferences.defaultZoom) {
            mapInstanceRef.current.getView().setZoom(preferences.defaultZoom);
            previousDefaultZoomRef.current = preferences.defaultZoom;
        }
        if (isInitialized && layerManagerRef.current) {
            // La clé avant le changement de provider : elle est utilisée à la
            // création de la couche de tuiles.
            layerManagerRef.current.setThunderforestApiKey(preferences.thunderforestApiKey ?? '');
            layerManagerRef.current.changeTileProvider(preferences.defaultProvider);
            layerManagerRef.current.setGeocacheIconScale(preferences.geocacheIconScale);
            layerManagerRef.current.setFoundGeocacheDisplayMode(preferences.foundGeocacheDisplayMode);
            layerManagerRef.current.setClusterThreshold(preferences.clusteringThreshold);
            layerManagerRef.current.setClusteringMode(preferences.clusteringMode);
        }
    }, [preferences, isInitialized]);

    // Initialisation de la carte
    React.useEffect(() => {
        if (!mapRef.current || isInitialized) {
            return;
        }

        // Créer la carte OpenLayers
        const map = new Map({
            target: mapRef.current,
            controls: defaultControls({
                zoom: true,
                zoomOptions: { zoomInTipLabel: 'Zoom avant', zoomOutTipLabel: 'Zoom arrière' },
                rotate: false
            }).extend([
                new ScaleLine(),
                new FullScreen({ tipLabel: 'Plein écran' })
            ]),
            interactions: defaultInteractions({
                doubleClickZoom: true,
                dragPan: true,
                mouseWheelZoom: true,
                pinchRotate: false,
                pinchZoom: true
            }),
            view: new View({
                center: fromLonLat([2.3522, 48.8566]), // Paris par défaut
                zoom: initialZoomRef.current,
                minZoom: 3,
                maxZoom: 19
            })
        });

        // Créer le gestionnaire de couches
        const layerManager = new MapLayerManager(map);

        // Distance de regroupement adaptée au zoom : large en vue régionale,
        // resserrée dans le détail, recalculée à chaque changement de résolution.
        const clusterSource = layerManager.getGeocacheClusterSource();
        const adaptClusterDistance = (): void => {
            const distance = clusterDistanceForZoom(map.getView().getZoom() ?? 6);
            if (clusterSource.getDistance() !== distance) {
                clusterSource.setDistance(distance);
            }
        };
        adaptClusterDistance();
        const clusterDistanceKey = map.getView().on('change:resolution', adaptClusterDistance);

        // Créer l'overlay pour le popup
        if (popupRef.current) {
            const overlay = new Overlay({
                element: popupRef.current,
                autoPan: false,  // ✅ Désactiver le recentrage automatique de la carte
                positioning: 'bottom-center',
                stopEvent: true,
                offset: [0, -10]
            });
            map.addOverlay(overlay);
            overlayRef.current = overlay;
        }

        // Déballe les features de cluster : un cluster d'une seule cache est remplacé
        // par la cache elle-même ; un cluster de plusieurs caches est signalé à part
        // pour pouvoir l'éclater (zoom) plutôt que d'ouvrir un popup.
        const unwrapClusterFeatures = (raw: Feature<Geometry>[]): {
            features: Feature<Geometry>[];
            multiCluster?: Feature<Geometry>;
        } => {
            const result: Feature<Geometry>[] = [];
            let multiCluster: Feature<Geometry> | undefined;
            for (const f of raw) {
                const inner = f.get('features') as Feature<Geometry>[] | undefined;
                if (Array.isArray(inner)) {
                    if (inner.length > 1) {
                        if (!multiCluster) {
                            multiCluster = f;
                        }
                    } else if (inner.length === 1) {
                        result.push(inner[0]);
                    }
                } else {
                    result.push(f);
                }
            }
            return { features: result, multiCluster };
        };

        // Éclate un cluster : zoom sur l'étendue des caches qu'il contient.
        const zoomToCluster = (clusterFeature: Feature<Geometry>): void => {
            const view = map.getView();
            const inner = clusterFeature.get('features') as Feature<Geometry>[] | undefined;
            const coords = (inner || [])
                .map(f => (f.getGeometry() as Point | undefined)?.getCoordinates())
                .filter((c): c is number[] => Array.isArray(c));

            const extent = calculateExtent(coords);
            if (extent) {
                view.fit(extent, { padding: [60, 60, 60, 60], maxZoom: 17, duration: mapDuration(300) });
                return;
            }

            const center = (clusterFeature.getGeometry() as Point | undefined)?.getCoordinates();
            if (center) {
                view.animate({ center, zoom: Math.min((view.getZoom() ?? 10) + 2, 19), duration: mapDuration(300) });
            }
        };

        /**
         * Ids des géocaches du tableau présentes sous le curseur : les clusters sont
         * déballés, et les waypoints, points détectés et caches voisines (absentes du
         * tableau) sont écartés.
         */
        const collectSelectableGeocacheIds = (raw: Feature<Geometry>[]): number[] => {
            const ids: number[] = [];
            const collect = (f: Feature<Geometry>): void => {
                const props = f.getProperties();
                if (typeof props.id !== 'number' || props.isWaypoint || props.isDetectedCoordinate) {
                    return;
                }
                if (!geocachesRef.current.some(gc => gc.id === props.id) || ids.includes(props.id)) {
                    return;
                }
                ids.push(props.id);
            };
            for (const f of raw) {
                const inner = f.get('features') as Feature<Geometry>[] | undefined;
                if (Array.isArray(inner)) {
                    inner.forEach(collect);
                } else {
                    collect(f);
                }
            }
            return ids;
        };

        // Ajouter le gestionnaire de clic gauche
        map.on('click', (evt) => {
            // Collecte de points de l'atelier géométrie en cours.
            if (workshop.pickRef.current) {
                workshop.pickRef.current(evt.coordinate);
                return;
            }
            // Tracé de sélection en cours : le clic alimente la forme, il
            // n'ouvre ni popup ni sélection de ligne.
            if (area.drawingRef.current) {
                area.drawingRef.current(evt.coordinate);
                return;
            }
            // Collecter toutes les features au pixel cliqué
            const rawFeatures: Feature<Geometry>[] = [];
            map.forEachFeatureAtPixel(evt.pixel, (f) => {
                if (f.get('geoappAreaOverlay')) {
                    return false; // Couche de sélection : jamais interceptée.
                }
                rawFeatures.push(f as Feature<Geometry>);
                return false; // Continue pour collecter toutes les features
            });

            // Ctrl+clic (Cmd sur macOS) : coche/décoche dans le tableau au lieu
            // d'ouvrir le popup ou d'éclater le cluster.
            const mouseEvent = evt.originalEvent as MouseEvent | undefined;
            if ((mouseEvent?.ctrlKey || mouseEvent?.metaKey) && onChangeListSelectionRef.current) {
                const selectableIds = collectSelectableGeocacheIds(rawFeatures);
                if (selectableIds.length > 0) {
                    requestListSelection(selectableIds, selectedGeocacheIdsRef.current, onChangeListSelectionRef.current ?? undefined);
                    return;
                }
            }

            const { features, multiCluster } = unwrapClusterFeatures(rawFeatures);

            // Clic sur un cluster de plusieurs caches : on l'éclate au lieu d'ouvrir un popup
            if (multiCluster) {
                setPopupData(null);
                if (overlayRef.current) {
                    overlayRef.current.setPosition(undefined);
                }

                // Caches superposées (mêmes coordonnées) : aucun zoom ne séparera
                // jamais le cluster, on propose directement la liste à choisir.
                const inner = (multiCluster.get('features') as Feature<Geometry>[] | undefined) || [];
                const innerCoords = inner
                    .map(f => (f.getGeometry() as Point | undefined)?.getCoordinates())
                    .filter((c): c is number[] => Array.isArray(c));
                const innerExtent = calculateExtent(innerCoords);
                const colocated = innerExtent !== null
                    && Math.abs(innerExtent[2] - innerExtent[0]) < 1e-6
                    && Math.abs(innerExtent[3] - innerExtent[1]) < 1e-6;

                if (colocated) {
                    setContextMenu({
                        items: inner.map(f => {
                            const p = f.getProperties() as GeocacheFeatureProperties;
                            return {
                                label: `${p.gc_code ?? 'Cache'}${p.name ? ` — ${p.name}` : ''}`,
                                iconClass: 'codicon codicon-location',
                                action: () => {
                                    setPopupData(p);
                                    const c = (f.getGeometry() as Point | undefined)?.getCoordinates();
                                    if (overlayRef.current && c) {
                                        overlayRef.current.setPosition(c);
                                    }
                                }
                            };
                        }),
                        x: mouseEvent?.clientX ?? 0,
                        y: mouseEvent?.clientY ?? 0
                    });
                    return;
                }

                zoomToCluster(multiCluster);
                return;
            }

            if (features.length === 0) {
                setPopupData(null);
                if (overlayRef.current) {
                    overlayRef.current.setPosition(undefined);
                }
                return;
            }

            // Trouver la meilleure feature à afficher
            // Priorité : géocache normale > waypoint > point détecté (brute force)
            let selectedFeature = features[0];
            let selectedProps = selectedFeature.getProperties();

            for (const f of features) {
                const props = f.getProperties();
                // Si on trouve une géocache avec un ID valide (pas juste un point détecté), on la prend
                if (props.id !== undefined && !props.isDetectedCoordinate) {
                    selectedFeature = f;
                    selectedProps = props;
                    break;
                }
                // Sinon, si on trouve un waypoint, on le garde en second choix
                if (props.isWaypoint && selectedProps.isDetectedCoordinate) {
                    selectedFeature = f;
                    selectedProps = props;
                }
            }

            const props = selectedProps as GeocacheFeatureProperties & {
                isDetectedCoordinate?: boolean;
                formatted?: string;
                pluginName?: string;
                gcCode?: string;
                latDecimal?: number;
                lonDecimal?: number;
                waypointTitle?: string;
                waypointNote?: string;
                sourceResultText?: string;
            };

            if (props.isDetectedCoordinate) {
                // Afficher un popup spécifique pour la coordonnée détectée
                const gcCode = props.gcCode || props.gc_code || 'Point détecté';

                // Essayer de retrouver la géocache correspondante pour récupérer le nom / type
                const matchingGeocache = geocachesRef.current.find(gc => gc.gc_code === gcCode);

                const popupContent = {
                    id: -1,
                    gc_code: gcCode,
                    // Pour un point détecté, on affiche en priorité le nom réel de la cache si on le connaît.
                    // Sinon, on se replie sur waypointTitle (envoyé par le frontend comme nom de cache).
                    name: matchingGeocache?.name || props.waypointTitle,
                    cache_type: matchingGeocache?.cache_type || props.formatted || 'Coordonnées temporaires',
                    difficulty: undefined,
                    terrain: undefined,
                    pluginName: props.pluginName,
                    formatted: props.formatted,
                    note: props.waypointNote || props.sourceResultText,
                    coordinates: {
                        decimal: props.latDecimal !== undefined && props.lonDecimal !== undefined
                            ? `${props.latDecimal.toFixed(6)}, ${props.lonDecimal.toFixed(6)}`
                            : undefined,
                        formatted: props.formatted
                    }
                } as any;

                setPopupData(popupContent);
                if (overlayRef.current) {
                    overlayRef.current.setPosition(evt.coordinate);
                }
                return;
            }

            if (props.id !== undefined) {
                if (props.isWaypoint) {
                    setPopupData({
                        ...props,
                        gc_code: 'Waypoint',
                        name: props.waypointLabel || props.name || 'Sans nom',
                        cache_type: props.cache_type || 'Waypoint'
                    });
                } else {
                    setPopupData(props);
                }
                if (overlayRef.current) {
                    overlayRef.current.setPosition(evt.coordinate);
                }
            }
        });

        // Ajouter le gestionnaire de clic droit (menu contextuel)
        const mapElement = mapRef.current;
        const handleContextMenu = (event: MouseEvent) => {
            event.preventDefault();

            // Tracé ou collecte en cours : pas de menu contextuel.
            if (area.drawingRef.current || workshop.pickRef.current) {
                return;
            }

            // Obtenir les coordonnées du clic sur la carte
            const pixel = map.getEventPixel(event);
            const coordinate = map.getCoordinateFromPixel(pixel);

            // Collecter toutes les features au pixel cliqué
            const rawFeatures: Feature<Geometry>[] = [];
            map.forEachFeatureAtPixel(pixel, (f) => {
                if (f.get('geoappAreaOverlay')) {
                    return false;
                }
                rawFeatures.push(f as Feature<Geometry>);
                return false; // Continue pour collecter toutes les features
            });

            // Déballer les clusters : on ignore les clusters multiples (le menu de
            // coordonnées par défaut sera affiché), et on déballe les singletons.
            const { features } = unwrapClusterFeatures(rawFeatures);

            if (features.length > 0) {
                // Trouver la meilleure feature pour le menu contextuel
                // Priorité : waypoint > géocache normale > point détecté
                let selectedProps = features[0].getProperties();

                for (const f of features) {
                    const props = f.getProperties();
                    // Priorité aux waypoints pour le menu contextuel
                    if (props.isWaypoint) {
                        selectedProps = props;
                        break;
                    }
                    // Ensuite les géocaches normales
                    if (props.id !== undefined && !props.isDetectedCoordinate && !selectedProps.isWaypoint) {
                        selectedProps = props;
                    }
                }

                const props = selectedProps as MenuFeatureProperties;

                const menuDeps: MapMenuDeps = {
                    callbacks: callbacksRef.current,
                    onNotify: callbacksRef.current.notify,
                    onImportAround: onImportAroundRef.current ?? undefined,
                    onChangeListSelection: onChangeListSelectionRef.current ?? undefined,
                    selectedGeocacheIds: selectedGeocacheIdsRef.current,
                    geocaches: geocachesRef.current,
                    groupHighlights: groupHighlightsRef.current,
                    setGroupHighlights
                };

                // Aiguillage vers le builder adapté à la feature cliquée. Si
                // aucun ne correspond, on retombe sur le menu de coordonnées.
                let featureItems: ContextMenuItem[] | undefined;
                if (props.isWaypoint) {
                    featureItems = buildWaypointMenuItems(props, menuDeps);
                } else if (props.isDetectedCoordinate) {
                    featureItems = buildDetectedCoordinateMenuItems(props, menuDeps);
                } else if (props.id !== undefined) {
                    featureItems = buildGeocacheMenuItems(props, menuDeps);
                }

                if (featureItems) {
                    setContextMenu({
                        items: featureItems,
                        x: event.clientX,
                        y: event.clientY
                    });
                    return;
                }
            }

            // Menu contextuel par défaut (coordonnées)
            if (coordinate) {
                const [lon, lat] = mapCoordinateToLonLat(coordinate);
                const groupIds = collectSelectableGeocacheIds(rawFeatures);
                const items = buildCoordinatesMenuItems(lon, lat, groupIds, {
                    callbacks: callbacksRef.current,
                    onNotify: callbacksRef.current.notify,
                    onImportAround: onImportAroundRef.current ?? undefined,
                    onChangeListSelection: onChangeListSelectionRef.current ?? undefined,
                    selectedGeocacheIds: selectedGeocacheIdsRef.current,
                    geocaches: geocachesRef.current,
                    groupHighlights: groupHighlightsRef.current,
                    setGroupHighlights
                });
                setContextMenu({
                    items,
                    x: event.clientX,
                    y: event.clientY
                });
            }
        };
        
        mapElement.addEventListener('contextmenu', handleContextMenu);

        mapInstanceRef.current = map;
        layerManagerRef.current = layerManager;
        setIsInitialized(true);

        if (onMapReady) {
            onMapReady(map);
        }

        // Cleanup lors du démontage
        return () => {
            unByKey(clusterDistanceKey);
            if (mapElement) {
                mapElement.removeEventListener('contextmenu', handleContextMenu);
            }
            if (layerManagerRef.current) {
                layerManagerRef.current.dispose();
            }
            if (mapInstanceRef.current) {
                mapInstanceRef.current.setTarget(undefined);
                mapInstanceRef.current = null;
            }
            setIsInitialized(false);
        };
    }, []);

    // Cible de recherche externe (palette universelle) : après la création de la
    // carte pour que le premier montage soit pris en compte, sans recréer la carte.
    React.useEffect(() => {
        if (searchTarget) {
            goToSearchResult(searchTarget);
        }
    }, [searchTarget, goToSearchResult]);

    // Gestion du resize
    React.useEffect(() => {
        if (!mapInstanceRef.current) {
            return;
        }

        const handleResize = () => {
            if (mapInstanceRef.current) {
                mapInstanceRef.current.updateSize();
            }
        };

        window.addEventListener('resize', handleResize);

        // Forcer un update après un court délai (pour les transitions CSS)
        const timeout = setTimeout(() => {
            handleResize();
        }, 100);

        return () => {
            window.removeEventListener('resize', handleResize);
            clearTimeout(timeout);
        };
    }, [isInitialized]);

    // Écoute des événements du MapService - Sélection de géocache
    React.useEffect(() => {
        if (!mapInstanceRef.current || !layerManagerRef.current) {
            return;
        }

        const disposable = mapService.onDidSelectGeocache(geocache => {
            if (geocache.mapId && geocache.mapId !== mapId) {
                return;
            }

            // Sans cible explicite, cloisonnement : la sélection ne concerne que
            // les cartes de travail et celles qui affichent cette géocache.
            if (!geocache.mapId && !acceptsExternalEvent(geocache.id, geocache.gc_code)) {
                return;
            }

            if (!mapInstanceRef.current || !layerManagerRef.current) {
                return;
            }

            // Mettre à jour l'état de la géocache sélectionnée
            setSelectedGeocacheId(geocache.id);

            // Sélectionner visuellement la géocache
            layerManagerRef.current.selectGeocache(geocache.id);

            // Centrer la carte sur la géocache
            const coordinate = lonLatToMapCoordinate(geocache.longitude, geocache.latitude);
            const view = mapInstanceRef.current.getView();
            view.animate({
                center: coordinate,
                zoom: Math.max(view.getZoom() || 10, 15),
                duration: mapDuration(500)
            });
        });

        return () => disposable.dispose();
    }, [isInitialized, mapId, mapService, onPreferenceChange, acceptsExternalEvent]);

    // Écoute des événements du MapService - Désélection
    React.useEffect(() => {
        if (!layerManagerRef.current) {
            return;
        }

        const disposable = mapService.onDidDeselectGeocache(() => {
            if (layerManagerRef.current) {
                layerManagerRef.current.deselectAllGeocaches();
            }
            // Remettre à zéro la géocache sélectionnée
            setSelectedGeocacheId(null);
            // Désactiver l'affichage des géocaches voisines
            setShowNearbyGeocaches(false);
            // Remettre à zéro les géocaches voisines
            setNearbyGeocaches([]);
        });

        return () => disposable.dispose();
    }, [isInitialized, mapService]);

    // Écoute des événements de mise en évidence d'une coordonnée détectée
    React.useEffect(() => {
        if (!mapInstanceRef.current || !layerManagerRef.current) {
            return;
        }

        const applyHighlight = (highlight?: DetectedCoordinateHighlight) => {

            if (!layerManagerRef.current) {
                return;
            }

            if (!highlight) {
                layerManagerRef.current.clearDetectedCoordinate();
                return;
            }

            // Cloisonnement : ignorer les points qui ne concernent pas cette carte.
            if (!acceptsExternalEvent(highlight.geocacheId, highlight.gcCode)) {
                return;
            }

            layerManagerRef.current.showDetectedCoordinate(highlight);

            const coordinate = lonLatToMapCoordinate(highlight.longitude, highlight.latitude);
            const view = mapInstanceRef.current?.getView();
            if (view) {
                const currentZoom = view.getZoom() ?? 13;
                view.animate({
                    center: coordinate,
                    duration: mapDuration(400),
                    zoom: currentZoom < 15 ? 15 : currentZoom
                });
            }
        };

        const disposable = mapService.onDidHighlightCoordinate(highlight => {
            applyHighlight(highlight);
        });

        // Listener pour les highlights multiples (Brute Force)
        const disposableMulti = mapService.onDidHighlightCoordinates(highlights => {

            if (!layerManagerRef.current) {
                return;
            }

            if (highlights.length === 0) {
                // Effacer tous les points
                layerManagerRef.current.clearDetectedCoordinate();
                return;
            }

            // Cloisonnement : ne garder que les points qui concernent cette carte ;
            // si aucun ne la concerne, l'événement est ignoré (la carte ne bouge pas).
            const relevant = highlights.filter(highlight => acceptsExternalEvent(highlight.geocacheId, highlight.gcCode));
            if (relevant.length === 0) {
                return;
            }

            // Afficher tous les points
            layerManagerRef.current.showMultipleDetectedCoordinates(relevant);

            // Centrer sur le premier point ou sur l'ensemble
            if (relevant.length > 0) {
                const firstPoint = relevant[0];
                const coordinate = lonLatToMapCoordinate(firstPoint.longitude, firstPoint.latitude);
                const view = mapInstanceRef.current?.getView();
                if (view) {
                    const currentZoom = view.getZoom() ?? 13;
                    view.animate({
                        center: coordinate,
                        duration: mapDuration(400),
                        zoom: currentZoom < 13 ? 13 : currentZoom
                    });
                }
            }
        });

        const lastHighlight = mapService.getLastHighlightedCoordinate();
        if (lastHighlight) {
            applyHighlight(lastHighlight);
        }

        return () => {
            applyHighlight(undefined);
            disposable.dispose();
            disposableMulti.dispose();
        };
    }, [isInitialized, mapService, acceptsExternalEvent]);

    // Overlay preview Formula Solver (zone/ligne/point estimés)
    React.useEffect(() => {
        if (!isInitialized || !layerManagerRef.current) {
            return;
        }

        const applyOverlay = (overlay: FormulaSolverPreviewOverlay | undefined) => {
            if (!layerManagerRef.current) {
                return;
            }
            if (!overlay) {
                layerManagerRef.current.clearFormulaSolverPreviewOverlay();
                return;
            }
            // Cloisonnement : ignorer l'overlay s'il ne concerne pas cette carte.
            if (!acceptsExternalEvent(overlay.geocacheId, overlay.gcCode)) {
                return;
            }
            layerManagerRef.current.setFormulaSolverPreviewOverlay(overlay);
        };

        const disposable = mapService.onDidUpdateFormulaSolverPreviewOverlay(overlay => {
            applyOverlay(overlay);
        });

        const last = mapService.getLastFormulaSolverPreviewOverlay();
        if (last) {
            applyOverlay(last);
        }

        return () => {
            applyOverlay(undefined);
            disposable.dispose();
        };
    }, [isInitialized, mapService, acceptsExternalEvent]);

    // ✅ Réagit aux changements de géocaches passées en props
    React.useEffect(() => {
        if (!mapInstanceRef.current || !layerManagerRef.current) {
            return;
        }

        if (geocaches.length === 0) {
            layerManagerRef.current.clearGeocaches();
            fittedGeocacheKeyRef.current = null;
            return;
        }

        // Synchronisation incrémentale sur la liste filtrée : seules les features
        // modifiées sont touchées ; les features filtrées sont retirées proprement.
        layerManagerRef.current.syncGeocaches(visibleGeocaches);

        // La clé de cadrage porte sur l'ensemble non filtré : filtrer ou réinitialiser
        // ne provoque jamais un recadrage de la carte.
        const geocacheKey = geocaches.map(gc => gc.id).join(',');
        if (fittedGeocacheKeyRef.current === geocacheKey) {
            // Même ensemble de géocaches (ex. rechargement d'une seule cache) → pas de recadrage
            return;
        }

        // Centrer la carte sur les géocaches
        const coordinates = geocaches.map(gc =>
            lonLatToMapCoordinate(gc.longitude, gc.latitude)
        );
        const extent = calculateExtent(coordinates);

        if (extent) {
            const view = mapInstanceRef.current.getView();
            view.fit(extent, {
                padding: [50, 50, 50, 50],
                maxZoom: 15,
                duration: mapDuration(500)
            });
            fittedGeocacheKeyRef.current = geocacheKey;
        }
    }, [visibleGeocaches, geocaches, isInitialized]);

    // Un changement de filtre retire des features : le popup et le menu
    // contextuel éventuellement ouverts pointaient vers un point obsolète.
    React.useEffect(() => {
        setPopupData(null);
        setContextMenu(null);
        if (overlayRef.current) {
            overlayRef.current.setPosition(undefined);
        }
    }, [filter]);

    // Escape ferme le popup quand le focus est dans la carte ou sans cible —
    // jamais quand un popover est ouvert ni quand une autre zone a le focus
    // (l'effet est attaché par carte, il ne gêne donc pas les autres cartes).
    React.useEffect(() => {
        if (!popupData) {
            return;
        }
        const handler = (event: KeyboardEvent): void => {
            if (event.key !== 'Escape') {
                return;
            }
            if (document.querySelector(':popover-open')) {
                return;
            }
            const active = document.activeElement;
            const canvas = mapRef.current;
            if (active && active !== document.body && canvas && !canvas.contains(active)) {
                return;
            }
            event.stopPropagation();
            setPopupData(null);
            overlayRef.current?.setPosition(undefined);
        };
        window.addEventListener('keydown', handler, true);
        return () => window.removeEventListener('keydown', handler, true);
    }, [popupData]);

    // « Trouvées » masquées + filtre « Trouvées » = filtre impossible : on
    // réinitialise l'état seul, le reste du filtre est conservé.
    React.useEffect(() => {
        if (foundGeocacheDisplayMode === 'hidden' && filter.state === 'found') {
            setFilter(current => current.state === 'found' ? { ...current, state: 'all' } : current);
        }
    }, [foundGeocacheDisplayMode, filter.state]);

    // La couche vide (plus de données) réinitialise le filtre local — jamais la caméra.
    React.useEffect(() => {
        if (geocaches.length === 0 && !isEmptyMapFilter(filter)) {
            setFilter(EMPTY_MAP_FILTER);
        }
    }, [geocaches, filter]);

    // Un popup qui visait un point disparu des données est refermé pour ne pas
    // afficher un point obsolète. Périmètre respectif : voisines contre la liste
    // filtrée, waypoint contre sa cache parente ; les overlays temporaires
    // (points détectés, id <= 0) ne sont pas concernés.
    React.useEffect(() => {
        if (!popupData) {
            return;
        }
        let stale = false;
        if (popupData.isWaypoint) {
            // Le waypoint survit tant que sa géocache parente reste affichée.
            stale = typeof popupData.parentGeocacheId === 'number'
                && !visibleGeocaches.some(gc => gc.id === popupData.parentGeocacheId);
        } else if (popupData.isNearby) {
            stale = typeof popupData.id === 'number'
                && !nearbyGeocaches.some(gc => gc.id === popupData.id);
        } else if (typeof popupData.id === 'number' && popupData.id > 0) {
            stale = !visibleGeocaches.some(gc => gc.id === popupData.id);
        }
        if (stale) {
            setPopupData(null);
            if (overlayRef.current) {
                overlayRef.current.setPosition(undefined);
            }
        }
    }, [geocaches, visibleGeocaches, nearbyGeocaches, popupData]);

    // Sélection par cases à cocher dans la liste des géocaches.
    // Déclaré après l'effet de synchronisation pour que les features existent déjà.
    React.useEffect(() => {
        if (!layerManagerRef.current) {
            return;
        }
        layerManagerRef.current.setListSelection(selectedGeocacheIds ?? []);
    }, [selectedGeocacheIds, visibleGeocaches, isInitialized]);

    // Tracés des sorties (carte des visites GPS).
    React.useEffect(() => {
        if (!layerManagerRef.current) {
            return;
        }
        layerManagerRef.current.setTrackLines(trackLines ?? []);
    }, [trackLines, isInitialized]);

    // Cercles de regroupement. Réappliqués après chaque synchronisation : les
    // waypoints sont recréés dès que leur cache change, et repartiraient sans couleur.
    React.useEffect(() => {
        layerManagerRef.current?.setGroupHighlights(groupHighlights);
    }, [groupHighlights, visibleGeocaches, isInitialized]);

    // Une géocache retirée de la carte emporte son cercle avec elle.
    React.useEffect(() => {
        const presentIds = new globalThis.Set(geocaches.map(gc => gc.id));
        setGroupHighlights(previous => {
            const stale = [...previous.keys()].filter(id => !presentIds.has(id));
            if (stale.length === 0) {
                return previous;
            }
            const next = new globalThis.Map(previous);
            for (const id of stale) {
                next.delete(id);
            }
            return next;
        });
    }, [geocaches]);

    // Gestion de l'affichage des géocaches voisines
    React.useEffect(() => {
        if (!layerManagerRef.current || !selectedGeocacheId || !showNearbyGeocaches || !onLoadNearbyGeocaches) {
            // Effacer les géocaches voisines si elles ne doivent pas être affichées
            if (layerManagerRef.current) {
                layerManagerRef.current.clearNearbyGeocaches();
            }
            // Remettre à zéro l'état des géocaches voisines
            setNearbyGeocaches([]);
            setNearbyLoading(false);
            return;
        }

        // Récupérer les géocaches voisines
        let cancelled = false;

        const fetchNearbyGeocaches = async () => {
            setNearbyLoading(true);
            try {
                const data = { nearby_geocaches: await onLoadNearbyGeocaches(selectedGeocacheId, 5) };
                if (cancelled) {
                    return;
                }

                // Convertir les données pour MapGeocache
                const nearbyGeocachesData: MapGeocache[] = data.nearby_geocaches.map((gc: any) => ({
                    id: gc.id,
                    gc_code: gc.gc_code,
                    name: gc.name,
                    cache_type: gc.cache_type,
                    latitude: gc.latitude,
                    longitude: gc.longitude,
                    difficulty: gc.difficulty,
                    terrain: gc.terrain,
                    found: gc.found,
                    is_corrected: gc.is_corrected,
                    status: gc.status,
                    solved: gc.solved
                }));

                // Mettre à jour l'état des géocaches voisines
                setNearbyGeocaches(nearbyGeocachesData);

                // Ajouter les géocaches voisines à la carte
                if (layerManagerRef.current) {
                    layerManagerRef.current.addNearbyGeocaches(nearbyGeocachesData);
                }

            } catch (error) {
                console.error('[MapView] Erreur lors de la récupération des géocaches voisines:', error);
            } finally {
                if (!cancelled) {
                    setNearbyLoading(false);
                }
            }
        };

        fetchNearbyGeocaches();

        return () => {
            cancelled = true;
        };

    }, [selectedGeocacheId, showNearbyGeocaches, isInitialized, onLoadNearbyGeocaches]);

    // Gestion de l'affichage des zones d'exclusion
    React.useEffect(() => {
        if (!layerManagerRef.current) {
            return;
        }

        if (showExclusionZones && (visibleGeocaches.length > 0 || nearbyGeocaches.length > 0)) {
            // Caches filtrées + voisines (couche indépendante, jamais filtrée).
            const allGeocaches = [...visibleGeocaches, ...nearbyGeocaches];
            layerManagerRef.current.showExclusionZones(allGeocaches);
        } else {
            layerManagerRef.current.clearExclusionZones();
        }
    }, [showExclusionZones, visibleGeocaches, nearbyGeocaches, isInitialized]);

    /**
     * Maintient le popup entièrement dans la zone de carte quand il s'ouvre près
     * d'un bord : mesuré via getPixelFromCoordinate + taille réelle de l'overlay,
     * l'offset de l'overlay est ajusté (l'ancre reste sur la coordonnée, aucun
     * recentrage ni autoPan). Réévalué si le contenu change de taille.
     */
    React.useLayoutEffect(() => {
        if (!popupData) {
            return;
        }
        const map = mapInstanceRef.current;
        const overlay = overlayRef.current;
        const element = popupRef.current;
        if (!map || !overlay || !element) {
            return;
        }

        const clamp = (): void => {
            const position = overlay.getPosition();
            const size = map.getSize();
            if (!position || !size) {
                return;
            }
            element.style.setProperty('--geoapp-map-popup-max-width', `${Math.max(1, size[0] - 20)}px`);
            element.style.setProperty('--geoapp-map-popup-max-height', `${Math.max(1, size[1] - 20)}px`);
            const pixel = map.getPixelFromCoordinate(position);
            if (!pixel) {
                return;
            }
            const w = element.offsetWidth;
            const h = element.offsetHeight;
            // Positionnement 'bottom-center' + offset par défaut [0, -10].
            const left = pixel[0] - w / 2;
            const right = pixel[0] + w / 2;
            const top = pixel[1] - h - 10;
            let dx = 0;
            let dy = 0;
            if (left < 8) {
                dx = 8 - left;
            } else if (right > size[0] - 8) {
                dx = (size[0] - 8) - right;
            }
            if (top < 8) {
                dy = 8 - top;
            }
            overlay.setOffset([dx, -10 + dy]);
        };

        clamp();
        const observer = new ResizeObserver(clamp);
        observer.observe(element);
        const sizeKey = map.on('change:size', clamp);
        return () => {
            observer.disconnect();
            unByKey(sizeKey);
            overlay.setOffset([0, -10]);
        };
    }, [popupData, isInitialized]);

    // Écoute des événements du MapService - Changement de fond de carte
    React.useEffect(() => {
        if (!layerManagerRef.current) {
            return;
        }

        const disposable = mapService.onDidChangeTileProvider(providerId => {
            if (layerManagerRef.current) {
                layerManagerRef.current.changeTileProvider(providerId);
                setCurrentProvider(providerId);
                // La préférence n'est PAS réécrite ici : elle l'est déjà par
                // l'initiateur du changement (la carte dont l'utilisateur a
                // touché le sélecteur, ou l'outil IA). Sans cela, chaque carte
                // ouverte écrivait la même préférence à chaque changement.
            }
        });

        return () => disposable.dispose();
    }, [isInitialized, mapService]);

    // Interface de changement de fond de carte (déclenchée par le panneau « Fonds »).
    const handleProviderChange = (providerId: string) => {
        if (!providerId || providerId === currentProvider) {
            return;
        }
        mapService.changeTileProvider(providerId);
        onPreferenceChange?.('geoApp.map.defaultProvider', providerId);
    };

    /**
     * Cadrage explicite sur les caches visibles : contrairement au cadrage
     * initial, il ne se déclenche que sur demande et tient compte du filtre.
     */
    const handleFitVisible = React.useCallback((): void => {
        const map = mapInstanceRef.current;
        if (!map) {
            return;
        }
        const coordinates = visibleGeocaches
            .filter(gc => Number.isFinite(gc.longitude) && Number.isFinite(gc.latitude))
            .map(gc => lonLatToMapCoordinate(gc.longitude, gc.latitude));
        const extent = calculateExtent(coordinates);
        if (!extent) {
            return;
        }
        const size = map.getSize() ?? [320, 320];
        const pad = Math.max(0, Math.min(100, Math.floor(Math.min(...size) / 6)));
        map.getView().fit(extent, {
            padding: [pad, pad, pad, pad],
            maxZoom: 17,
            duration: mapDuration(500)
        });
    }, [visibleGeocaches]);

    const handleNearbyToggle = (checked: boolean) => {
        setShowNearbyGeocaches(checked);
        onPreferenceChange?.('geoApp.map.showNearbyGeocaches', checked);
    };

    const handleExclusionToggle = (checked: boolean) => {
        setShowExclusionZones(checked);
        onPreferenceChange?.('geoApp.map.showExclusionZones', checked);
    };

    const handleLabelModeChange = (value: MapLabelMode) => {
        setLabelMode(value);
    };

    const handleIconScaleChange = (value: number) => {
        setGeocacheIconScale(value);
        onPreferenceChange?.('geoApp.map.geocacheIconScale', value);
    };

    const handleFoundDisplayModeChange = (value: FoundGeocacheDisplayMode) => {
        setFoundGeocacheDisplayMode(value);
        onPreferenceChange?.('geoApp.map.foundGeocacheDisplayMode', value);
    };

    const handleClusteringModeChange = (value: ClusteringMode) => {
        setClusteringMode(value);
        onPreferenceChange?.('geoApp.map.clusteringMode', value);
    };

    return (
        <div className="geoapp-map-view">
            {/* Barre d'outils */}
            <MapToolbar
                presentation={presentation}
                geocodingConfig={geocodingConfig}
                onNotify={notify}
                onGoToSearchResult={goToSearchResult}
                onClearSearchResult={clearSearchResultMarker}
                searchTarget={searchTarget}
                currentProvider={currentProvider}
                hasThunderforestKey={Boolean(preferences?.thunderforestApiKey?.trim())}
                onProviderChange={handleProviderChange}
                geocaches={geocaches}
                visibleCount={visibleGeocaches.length}
                filter={filter}
                onFilterChange={setFilter}
                onFitVisible={handleFitVisible}
                showNearbyGeocaches={showNearbyGeocaches}
                nearbyDisabled={!selectedGeocacheId}
                nearbyLoading={nearbyLoading}
                onNearbyToggle={handleNearbyToggle}
                showExclusionZones={showExclusionZones}
                onExclusionToggle={handleExclusionToggle}
                foundGeocacheDisplayMode={foundGeocacheDisplayMode}
                onFoundDisplayModeChange={handleFoundDisplayModeChange}
                geocacheIconScale={geocacheIconScale}
                onIconScaleChange={handleIconScaleChange}
                labelMode={labelMode}
                onLabelModeChange={handleLabelModeChange}
                clusteringMode={clusteringMode}
                onClusteringModeChange={handleClusteringModeChange}
                areaSelection={(
                    <React.Fragment>
                        <span style={{ display: workshop.picking ? 'none' : 'contents' }}>
                            {area.trigger}
                        </span>
                        {workshop.trigger}
                    </React.Fragment>
                )}
            />

            {/* Ruban de sélection géographique (tracé en cours ou résultat) */}
            {!workshop.picking && area.strip}

            {/* Ruban de collecte de points de l'atelier géométrie */}
            {workshop.strip}

            {/* Conteneur de la carte */}
            <div ref={mapRef} className="geoapp-map-view__canvas">
                {/* Popup d'information */}
                <MapPopup
                    popupRef={popupRef}
                    data={popupData}
                    onClose={() => {
                        setPopupData(null);
                        if (overlayRef.current) {
                            overlayRef.current.setPosition(undefined);
                        }
                    }}
                    onOpenGeocacheDetails={openGeocacheDetails}
                />
            </div>

            {/* Menu contextuel */}
            {contextMenu && (
                <ContextMenu
                    items={contextMenu.items}
                    x={contextMenu.x}
                    y={contextMenu.y}
                    onClose={() => setContextMenu(null)}
                />
            )}
        </div>
    );
};

