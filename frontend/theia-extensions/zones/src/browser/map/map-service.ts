import { injectable } from '@theia/core/shared/inversify';
import { Emitter, Event as TheiaEvent } from '@theia/core/lib/common/event';
import { Coordinate } from 'ol/coordinate';
import { MapGeocache } from './map-layer-manager';

/**
 * Interface pour l'état de la vue de la carte.
 *
 * Contrat : `center` est toujours en **[longitude, latitude] WGS84** (degrés),
 * jamais en unités Web Mercator — la conversion depuis la vue OpenLayers est
 * faite dans `MapWidget` au moment du `moveend`.
 */
export interface MapViewState {
    center: Coordinate;
    zoom: number;
}

/**
 * Interface pour une géocache sélectionnée
 */
export interface SelectedGeocache {
    id: number;
    gc_code: string;
    name: string;
    latitude: number;
    longitude: number;
    cache_type: string;
    mapId?: string;
}

export interface DetectedCoordinateHighlight {
    latitude: number;
    longitude: number;
    formatted?: string;
    gcCode?: string;
    geocacheId?: number; // ID de la géocache associée
    pluginName?: string;
    autoSaved?: boolean;
    replaceExisting?: boolean;
    waypointTitle?: string;
    waypointNote?: string;
    sourceResultText?: string;
    interactionType?: string; // Added interactionType property
    interactionData?: any; // Added interactionData property
    bruteForceId?: string; // ID pour identification brute force
}

export type FormulaSolverPreviewOverlayKind = 'point' | 'bbox' | 'line-lat' | 'line-lon';

export interface FormulaSolverPreviewCircle {
    centerLat: number;
    centerLon: number;
    radiusMeters: number;
}

export interface FormulaSolverPreviewBounds {
    minLat: number;
    maxLat: number;
    minLon: number;
    maxLon: number;
}

export interface FormulaSolverPreviewCandidate {
    kind: FormulaSolverPreviewOverlayKind;
    bounds: FormulaSolverPreviewBounds;
    formatted?: string;
}

export interface FormulaSolverPreviewOverlay {
    circle?: FormulaSolverPreviewCircle;
    /**
     * Candidate "brut" (avant contrainte 2 miles). Sert à visualiser quand on est hors zone.
     */
    candidateRaw?: FormulaSolverPreviewCandidate;
    /**
     * Candidate "clippé" (dans la contrainte 2 miles), si calculable.
     */
    candidateClipped?: FormulaSolverPreviewCandidate;
    gcCode?: string;
    geocacheId?: number;
}

interface DetectedCoordinateHighlightEventDetail {
    gcCode?: string;
    geocacheId?: number; // ID de la géocache associée
    pluginName?: string;
    coordinates?: {
        latitude?: number;
        longitude?: number;
        formatted?: string;
    };
    autoSaved?: boolean;
    replaceExisting?: boolean;
    waypointTitle?: string;
    waypointNote?: string;
    sourceResultText?: string;
    interactionType?: string; // Added interactionType property
    interactionData?: any; // Added interactionData property
    bruteForceId?: string; // ID pour identification brute force
}

interface FormulaSolverPreviewOverlayEventDetail {
    circle?: {
        centerLat?: number;
        centerLon?: number;
        radiusMeters?: number;
    };
    candidateRaw?: {
        kind?: FormulaSolverPreviewOverlayKind;
        bounds?: {
            minLat?: number;
            maxLat?: number;
            minLon?: number;
            maxLon?: number;
        };
        formatted?: string;
    };
    candidateClipped?: {
        kind?: FormulaSolverPreviewOverlayKind;
        bounds?: {
            minLat?: number;
            maxLat?: number;
            minLon?: number;
            maxLon?: number;
        };
        formatted?: string;
    };
    formatted?: string;
    gcCode?: string;
    geocacheId?: number;
}

/**
 * Demande de modification de la sélection du tableau, émise depuis une carte
 * (Ctrl+clic ou menu contextuel).
 */
export interface ListSelectionRequest {
    /** Identifiant du `MapWidget` à l'origine de la demande (le tableau filtre dessus). */
    mapId?: string;
    /** Géocaches concernées (ignoré pour `clear`). */
    geocacheIds: number[];
    /** `toggle` bascule chaque cache, `add`/`remove` forcent, `clear` vide la sélection. */
    mode: 'toggle' | 'add' | 'remove' | 'clear';
}

/**
 * Service singleton pour gérer l'état partagé de la carte
 * 
 * Ce service permet la synchronisation entre :
 * - Le tableau des géocaches
 * - La carte dans le Bottom Layer
 * - Les autres widgets qui interagissent avec la carte
 */
@injectable()
export class MapService {
    // Événements pour la sélection de géocaches
    private readonly onDidSelectGeocacheEmitter = new Emitter<SelectedGeocache>();
    readonly onDidSelectGeocache: TheiaEvent<SelectedGeocache> = this.onDidSelectGeocacheEmitter.event;

    // Événements pour la désélection
    private readonly onDidDeselectGeocacheEmitter = new Emitter<void>();
    readonly onDidDeselectGeocache: TheiaEvent<void> = this.onDidDeselectGeocacheEmitter.event;

    // Événements pour le changement de vue
    private readonly onDidChangeViewEmitter = new Emitter<MapViewState>();
    readonly onDidChangeView: TheiaEvent<MapViewState> = this.onDidChangeViewEmitter.event;

    // Événements pour le chargement de géocaches
    private readonly onDidLoadGeocachesEmitter = new Emitter<MapGeocache[]>();
    readonly onDidLoadGeocaches: TheiaEvent<MapGeocache[]> = this.onDidLoadGeocachesEmitter.event;

    // Événements pour le changement de fond de carte
    private readonly onDidChangeTileProviderEmitter = new Emitter<string>();
    readonly onDidChangeTileProvider: TheiaEvent<string> = this.onDidChangeTileProviderEmitter.event;

    // Événement pour mettre en avant une coordonnée détectée (Plugin Executor → Carte)
    private readonly onDidHighlightCoordinateEmitter = new Emitter<DetectedCoordinateHighlight | undefined>();
    readonly onDidHighlightCoordinate: TheiaEvent<DetectedCoordinateHighlight | undefined> = this.onDidHighlightCoordinateEmitter.event;

    // Événement pour les highlights multiples (Brute Force)
    private readonly onDidHighlightCoordinatesEmitter = new Emitter<DetectedCoordinateHighlight[]>();
    readonly onDidHighlightCoordinates: TheiaEvent<DetectedCoordinateHighlight[]> = this.onDidHighlightCoordinatesEmitter.event;

    // Événement pour l'overlay "preview" du Formula Solver (zone/ligne/point estimés)
    private readonly onDidUpdateFormulaSolverPreviewOverlayEmitter = new Emitter<FormulaSolverPreviewOverlay | undefined>();
    readonly onDidUpdateFormulaSolverPreviewOverlay: TheiaEvent<FormulaSolverPreviewOverlay | undefined> = this.onDidUpdateFormulaSolverPreviewOverlayEmitter.event;

    // Événement émis quand le contexte d'une carte change (renommage, rattachement à une zone)
    private readonly onDidChangeMapContextEmitter = new Emitter<string>();
    readonly onDidChangeMapContext: TheiaEvent<string> = this.onDidChangeMapContextEmitter.event;

    // Sélection demandée depuis une carte (Ctrl+clic, menu contextuel) → tableau
    private readonly onDidRequestListSelectionEmitter = new Emitter<ListSelectionRequest>();
    readonly onDidRequestListSelection: TheiaEvent<ListSelectionRequest> = this.onDidRequestListSelectionEmitter.event;

    // État interne
    private selectedGeocache: SelectedGeocache | null = null;
    private currentView: MapViewState | null = null;
    private loadedGeocaches: MapGeocache[] = [];
    private currentTileProvider: string = 'osm';
    private lastHighlightedCoordinate: DetectedCoordinateHighlight | undefined;
    private highlightedCoordinates: DetectedCoordinateHighlight[] = [];
    private lastFormulaSolverPreviewOverlay: FormulaSolverPreviewOverlay | undefined;

    constructor() {
        if (typeof window !== 'undefined') {
            window.addEventListener('geoapp-map-highlight-coordinate', this.handleHighlightCoordinateEvent as EventListener);
            window.addEventListener('geoapp-map-highlight-coordinates', this.handleHighlightCoordinatesEvent as EventListener);
            window.addEventListener('geoapp-map-highlight-clear', this.handleHighlightClearEvent as EventListener);
            window.addEventListener('geoapp-map-remove-brute-force-point', this.handleRemoveBruteForcePointEvent as EventListener);
            window.addEventListener('geoapp-map-formula-solver-preview-overlay', this.handleFormulaSolverPreviewOverlayEvent as EventListener);
            window.addEventListener('geoapp-map-formula-solver-preview-overlay-clear', this.handleFormulaSolverPreviewOverlayClearEvent as EventListener);
        }
    }

    private toHighlight(detail?: DetectedCoordinateHighlightEventDetail): DetectedCoordinateHighlight | undefined {
        if (!detail?.coordinates) {
            console.warn('[MapService] Highlight event ignoré: detail.coordinates absent', detail);
            return undefined;
        }

        const { latitude, longitude, formatted } = detail.coordinates;
        if (typeof latitude !== 'number' || typeof longitude !== 'number') {
            console.warn('[MapService] Highlight event ignoré: latitude/longitude non numériques', detail.coordinates);
            return undefined;
        }

        return {
            latitude,
            longitude,
            formatted,
            gcCode: detail.gcCode,
            geocacheId: detail.geocacheId,
            pluginName: detail.pluginName,
            autoSaved: detail.autoSaved,
            replaceExisting: detail.replaceExisting,
            waypointTitle: detail.waypointTitle,
            waypointNote: detail.waypointNote,
            sourceResultText: detail.sourceResultText,
            bruteForceId: detail.bruteForceId
        };
    }

    private handleHighlightCoordinateEvent = (event: Event): void => {
        const highlight = this.toHighlight((event as CustomEvent<DetectedCoordinateHighlightEventDetail>).detail);
        if (highlight) {
            this.highlightDetectedCoordinate(highlight);
        }
    };

    /**
     * Lot de coordonnées (brute force) : remplace tous les points en une seule fois.
     */
    private handleHighlightCoordinatesEvent = (event: Event): void => {
        const details = (event as CustomEvent<{ highlights?: DetectedCoordinateHighlightEventDetail[] }>).detail?.highlights;
        if (!Array.isArray(details)) {
            console.warn('[MapService] Highlight event ignoré: detail.highlights absent');
            return;
        }

        const highlights: DetectedCoordinateHighlight[] = [];
        for (const detail of details) {
            const highlight = this.toHighlight(detail);
            if (highlight) {
                highlights.push(highlight);
            }
        }
        this.highlightDetectedCoordinates(highlights);
    };

    private handleHighlightClearEvent = (): void => {
        this.clearHighlightedCoordinate();
    };

    private handleFormulaSolverPreviewOverlayEvent = (event: Event): void => {
        const customEvent = event as CustomEvent<FormulaSolverPreviewOverlayEventDetail>;
        const detail = customEvent.detail;

        const overlay: FormulaSolverPreviewOverlay = {
            gcCode: detail?.gcCode,
            geocacheId: detail?.geocacheId
        };

        const c = detail?.circle;
        if (c && typeof c.centerLat === 'number' && typeof c.centerLon === 'number' && typeof c.radiusMeters === 'number') {
            if (isFinite(c.centerLat) && isFinite(c.centerLon) && isFinite(c.radiusMeters) && c.radiusMeters > 0) {
                overlay.circle = {
                    centerLat: c.centerLat,
                    centerLon: c.centerLon,
                    radiusMeters: c.radiusMeters
                };
            }
        }

        const parseCandidate = (candidate: any, label: string): FormulaSolverPreviewCandidate | undefined => {
            const kind = candidate?.kind;
            const b = candidate?.bounds;
            if (!kind || !b) {
                return undefined;
            }
            const minLat = b.minLat;
            const maxLat = b.maxLat;
            const minLon = b.minLon;
            const maxLon = b.maxLon;
            if ([minLat, maxLat, minLon, maxLon].some(v => typeof v !== 'number' || !isFinite(v as number))) {
                console.warn(`[MapService] Preview overlay ignoré: ${label}.bounds invalides`, b);
                return undefined;
            }
            return {
                kind,
                bounds: {
                    minLat: Math.min(minLat as number, maxLat as number),
                    maxLat: Math.max(minLat as number, maxLat as number),
                    minLon: Math.min(minLon as number, maxLon as number),
                    maxLon: Math.max(minLon as number, maxLon as number)
                },
                formatted: candidate.formatted
            };
        };

        const raw = parseCandidate(detail?.candidateRaw, 'candidateRaw');
        const clipped = parseCandidate(detail?.candidateClipped, 'candidateClipped');
        if (raw) {
            overlay.candidateRaw = raw;
        }
        if (clipped) {
            overlay.candidateClipped = clipped;
        }

        if (!overlay.circle && !overlay.candidateRaw && !overlay.candidateClipped) {
            console.warn('[MapService] Preview overlay ignoré: ni circle ni candidate valides', detail);
            return;
        }

        this.setFormulaSolverPreviewOverlay(overlay);
    };

    private handleFormulaSolverPreviewOverlayClearEvent = (): void => {
        this.setFormulaSolverPreviewOverlay(undefined);
    };

    private handleRemoveBruteForcePointEvent = (event: Event): void => {
        const customEvent = event as CustomEvent<{ bruteForceId: string }>;
        const { bruteForceId } = customEvent.detail;
        
        if (!bruteForceId) {
            console.warn('[MapService] Remove event ignoré: bruteForceId manquant');
            return;
        }

        this.removeBruteForcePoint(bruteForceId);
    };

    /**
     * Sélectionne une géocache et notifie tous les écouteurs
     */
    selectGeocache(geocache: SelectedGeocache): void {
        this.selectedGeocache = geocache;
        this.onDidSelectGeocacheEmitter.fire(geocache);
    }

    setFormulaSolverPreviewOverlay(overlay?: FormulaSolverPreviewOverlay): void {
        this.lastFormulaSolverPreviewOverlay = overlay;
        this.onDidUpdateFormulaSolverPreviewOverlayEmitter.fire(overlay);
    }

    getLastFormulaSolverPreviewOverlay(): FormulaSolverPreviewOverlay | undefined {
        return this.lastFormulaSolverPreviewOverlay;
    }

    /**
     * Demande au tableau de la zone de modifier sa sélection (cases à cocher).
     * Le sens inverse (tableau → carte) passe directement par `MapWidget`.
     */
    requestListSelection(request: ListSelectionRequest): void {
        this.onDidRequestListSelectionEmitter.fire(request);
    }

    /**
     * Désélectionne la géocache actuelle
     */
    deselectGeocache(): void {
        this.selectedGeocache = null;
        this.onDidDeselectGeocacheEmitter.fire();
    }

    /**
     * Récupère la géocache actuellement sélectionnée
     */
    getSelectedGeocache(): SelectedGeocache | null {
        return this.selectedGeocache;
    }

    /**
     * Centre la vue sur des coordonnées décimales sans sélectionner de géocache
     * (utilisé par le tool IA `aide_map_center`).
     */
    centerOnCoordinates(latitude: number, longitude: number, zoom?: number): void {
        this.updateView([longitude, latitude], zoom ?? this.currentView?.zoom ?? 15);
        this.onDidChangeViewEmitter.fire(this.currentView!);
    }

    /**
     * Enregistre l'état de la vue de la carte **sans émettre d'événement**.
     *
     * C'est un simple rapport d'état, appelé par les widgets à chaque `moveend`.
     * Il ne doit pas déclencher `onDidChangeView` : celui-ci est réservé aux
     * *demandes* de centrage (`centerOnCoordinates`, `centerOnGeocache`), sans
     * quoi la carte générale — qui applique ces demandes — suivrait les
     * déplacements de toutes les autres cartes.
     */
    updateView(center: Coordinate, zoom: number): void {
        this.currentView = { center, zoom };
    }

    /**
     * Récupère l'état actuel de la vue
     */
    getCurrentView(): MapViewState | null {
        return this.currentView;
    }

    /**
     * Charge une liste de géocaches et notifie les écouteurs
     */
    loadGeocaches(geocaches: MapGeocache[]): void {
        this.loadedGeocaches = geocaches;
        this.onDidLoadGeocachesEmitter.fire(geocaches);
    }

    /**
     * Ajoute une géocache à la liste actuelle
     */
    addGeocache(geocache: MapGeocache): void {
        this.loadedGeocaches.push(geocache);
        this.onDidLoadGeocachesEmitter.fire(this.loadedGeocaches);
    }

    /**
     * Supprime une géocache de la liste actuelle
     */
    removeGeocache(geocacheId: number): void {
        this.loadedGeocaches = this.loadedGeocaches.filter(gc => gc.id !== geocacheId);
        this.onDidLoadGeocachesEmitter.fire(this.loadedGeocaches);
    }

    /**
     * Récupère toutes les géocaches chargées
     */
    getLoadedGeocaches(): MapGeocache[] {
        return [...this.loadedGeocaches];
    }

    /**
     * Efface toutes les géocaches chargées
     */
    clearGeocaches(): void {
        this.loadedGeocaches = [];
        this.onDidLoadGeocachesEmitter.fire([]);
    }

    /**
     * Change le fournisseur de tuiles (fond de carte)
     */
    changeTileProvider(providerId: string): void {
        this.currentTileProvider = providerId;
        this.onDidChangeTileProviderEmitter.fire(providerId);
    }

    /**
     * Récupère le fournisseur de tuiles actuel
     */
    getCurrentTileProvider(): string {
        return this.currentTileProvider;
    }

    /**
     * Met en évidence une coordonnée détectée sur la carte et notifie les listeners.
     */
    highlightDetectedCoordinate(coordinate: DetectedCoordinateHighlight): void {
        this.lastHighlightedCoordinate = coordinate;
        
        // Gérer replaceExisting pour les highlights multiples
        if (coordinate.replaceExisting === false) {
            // Ajouter au tableau existant
            this.highlightedCoordinates.push(coordinate);
        } else {
            // Remplacer tout (comportement par défaut)
            this.highlightedCoordinates = [coordinate];
        }
        
        // Émettre l'événement unique (rétrocompatibilité)
        this.onDidHighlightCoordinateEmitter.fire(coordinate);
        
        // Émettre l'événement multiple (nouveau)
        this.onDidHighlightCoordinatesEmitter.fire([...this.highlightedCoordinates]);
    }

    /**
     * Supprime un point brute force spécifique par son ID
     */
    /**
     * Remplace tous les points mis en avant par un lot, avec une seule notification
     * (au lieu d'une par point, chacune reconstruisant toute la couche).
     */
    highlightDetectedCoordinates(coordinates: DetectedCoordinateHighlight[]): void {
        if (coordinates.length === 0) {
            this.clearHighlightedCoordinate();
            return;
        }
        this.lastHighlightedCoordinate = coordinates[coordinates.length - 1];
        this.highlightedCoordinates = [...coordinates];
        this.onDidHighlightCoordinatesEmitter.fire([...this.highlightedCoordinates]);
    }

    removeBruteForcePoint(bruteForceId: string): void {
        
        // Retirer du tableau
        this.highlightedCoordinates = this.highlightedCoordinates.filter(
            coord => coord.bruteForceId !== bruteForceId
        );
        
        // Émettre l'événement mis à jour
        this.onDidHighlightCoordinatesEmitter.fire([...this.highlightedCoordinates]);
    }

    /**
     * Efface la coordonnée détectée actuellement mise en évidence.
     */
    clearHighlightedCoordinate(): void {
        this.lastHighlightedCoordinate = undefined;
        this.highlightedCoordinates = [];
        this.onDidHighlightCoordinateEmitter.fire(undefined);
        this.onDidHighlightCoordinatesEmitter.fire([]);
    }

    /**
     * Récupère la dernière coordonnée détectée mise en évidence (si disponible).
     */
    getLastHighlightedCoordinate(): DetectedCoordinateHighlight | undefined {
        return this.lastHighlightedCoordinate;
    }

    /**
     * Récupère toutes les coordonnées détectées mises en évidence.
     */
    getHighlightedCoordinates(): DetectedCoordinateHighlight[] {
        return [...this.highlightedCoordinates];
    }

    /**
     * Centre la carte sur une géocache spécifique
     * Cette méthode est utilisée par le tableau pour centrer la carte
     */
    centerOnGeocache(geocache: SelectedGeocache, zoom?: number): void {
        this.selectGeocache(geocache);
        
        // Si un zoom est spécifié, demander aussi la vue correspondante
        // (l'événement est émis après celui de sélection : c'est le zoom
        // demandé qui l'emporte).
        if (zoom !== undefined) {
            const coordinate: Coordinate = [geocache.longitude, geocache.latitude];
            this.updateView(coordinate, zoom);
            this.onDidChangeViewEmitter.fire(this.currentView!);
        }
    }

    /**
     * Centre la carte sur un ensemble de géocaches (calcul de l'étendue optimale)
     */
    centerOnGeocaches(geocaches: SelectedGeocache[]): void {
        if (geocaches.length === 0) {
            return;
        }

        if (geocaches.length === 1) {
            this.centerOnGeocache(geocaches[0], 15);
            return;
        }

        // Pour plusieurs géocaches, on va simplement centrer sur la première
        // Le MapView calculera l'étendue optimale
        this.loadGeocaches(geocaches.map(gc => ({
            id: gc.id,
            gc_code: gc.gc_code,
            name: gc.name,
            cache_type: gc.cache_type,
            latitude: gc.latitude,
            longitude: gc.longitude
        })));
    }

    /**
     * Signale qu'une carte a changé de contexte (libellé, zone associée) afin que le
     * gestionnaire de cartes rafraîchisse sa liste.
     */
    notifyMapContextChanged(mapId: string): void {
        this.onDidChangeMapContextEmitter.fire(mapId);
    }

    /**
     * Nettoie les ressources
     */
    dispose(): void {
        this.onDidRequestListSelectionEmitter.dispose();
        this.onDidSelectGeocacheEmitter.dispose();
        this.onDidDeselectGeocacheEmitter.dispose();
        this.onDidChangeViewEmitter.dispose();
        this.onDidLoadGeocachesEmitter.dispose();
        this.onDidChangeTileProviderEmitter.dispose();
        this.onDidHighlightCoordinateEmitter.dispose();
        this.onDidHighlightCoordinatesEmitter.dispose();
        this.onDidUpdateFormulaSolverPreviewOverlayEmitter.dispose();
        this.onDidChangeMapContextEmitter.dispose();

        if (typeof window !== 'undefined') {
            window.removeEventListener('geoapp-map-highlight-coordinate', this.handleHighlightCoordinateEvent as EventListener);
            window.removeEventListener('geoapp-map-highlight-coordinates', this.handleHighlightCoordinatesEvent as EventListener);
            window.removeEventListener('geoapp-map-highlight-clear', this.handleHighlightClearEvent as EventListener);
            window.removeEventListener('geoapp-map-remove-brute-force-point', this.handleRemoveBruteForcePointEvent as EventListener);
            window.removeEventListener('geoapp-map-formula-solver-preview-overlay', this.handleFormulaSolverPreviewOverlayEvent as EventListener);
            window.removeEventListener('geoapp-map-formula-solver-preview-overlay-clear', this.handleFormulaSolverPreviewOverlayClearEvent as EventListener);
        }
    }
}


