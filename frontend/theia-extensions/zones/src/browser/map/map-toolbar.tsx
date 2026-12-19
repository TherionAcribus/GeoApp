import * as React from 'react';
import { Button, IconButton, SearchInput } from 'geoapp-ui';
import { MapExplorerTools } from './map-explorer-tools';
import { MapLabelMode, ClusteringMode, MapGeocache } from './map-layer-manager';
import type { MapFilter } from './map-exploration';
import { FoundGeocacheDisplayMode } from './map-geocache-style-sprite';
import {
    geocodeAddress,
    GeocodingConfig,
    GeocodingResult,
    GEOCODING_PROVIDER_LABELS,
    MapSearchTarget
} from './map-geocoding';
import { MapNotifyKind } from './map-view';
import type { MapPresentation } from './map-placement';

export interface MapToolbarProps {
    /** Présentation du conteneur (zone, agrandissement, déplacement). */
    presentation?: MapPresentation;

    /** Configuration du géocodage (fournisseur, clé, fallback, langue). */
    geocodingConfig: GeocodingConfig;
    onNotify: (kind: MapNotifyKind, message: string) => void;
    /** Centrage/zoom de la carte sur un résultat + affichage du marqueur. */
    onGoToSearchResult: (result: GeocodingResult) => void;
    /** Effacement du marqueur de recherche sur la carte. */
    onClearSearchResult: () => void;
    /** Cible poussée par la palette : pré-remplit le champ sans déclencher de géocodage. */
    searchTarget?: MapSearchTarget;

    currentProvider: string;
    /** Une clé Thunderforest est configurée (le fond « cycle » est alors proposé). */
    hasThunderforestKey: boolean;
    onProviderChange: (providerId: string) => void;

    /** Caches de la carte (non filtrées) et compteur visible, pour « Filtrer ». */
    geocaches: MapGeocache[];
    visibleCount: number;
    filter: MapFilter;
    onFilterChange: (filter: MapFilter) => void;
    onFitVisible: () => void;

    showNearbyGeocaches: boolean;
    nearbyDisabled: boolean;
    nearbyLoading: boolean;
    onNearbyToggle: (checked: boolean) => void;

    showExclusionZones: boolean;
    onExclusionToggle: (checked: boolean) => void;

    foundGeocacheDisplayMode: FoundGeocacheDisplayMode;
    onFoundDisplayModeChange: (value: FoundGeocacheDisplayMode) => void;

    geocacheIconScale: number;
    onIconScaleChange: (value: number) => void;

    labelMode: MapLabelMode;
    onLabelModeChange: (value: MapLabelMode) => void;

    clusteringMode: ClusteringMode;
    onClusteringModeChange: (value: ClusteringMode) => void;

    /** Bouton + panneau de sélection géographique, fournis par la vue. */
    areaSelection?: React.ReactNode;
}

/**
 * Barre d'outils de la carte : recherche textuelle d'adresse/lieu (autonome,
 * l'état de recherche vit ici), bascules d'usage courant et panneau « Affichage »
 * pour les réglages rares (trouvées, taille des icônes, intitulés, regroupement).
 */
export const MapToolbar: React.FC<MapToolbarProps> = props => {
    const {
        geocodingConfig,
        onNotify,
        onGoToSearchResult,
        onClearSearchResult,
        presentation
    } = props;

    // Recherche textuelle d'adresse / lieu
    const [searchQuery, setSearchQuery] = React.useState('');
    const [searchResults, setSearchResults] = React.useState<GeocodingResult[]>([]);
    const [searchLoading, setSearchLoading] = React.useState(false);
    const [showSearchResults, setShowSearchResults] = React.useState(false);
    const searchBoxRef = React.useRef<HTMLDivElement>(null);
    const searchRequestIdRef = React.useRef(0);

    const handleSearchSubmit = React.useCallback(async (event?: React.FormEvent): Promise<void> => {
        event?.preventDefault();

        const query = searchQuery.trim();
        if (!query) {
            return;
        }

        const requestId = ++searchRequestIdRef.current;
        setSearchLoading(true);
        setShowSearchResults(false);

        try {
            const outcome = await geocodeAddress(query, geocodingConfig);
            if (requestId !== searchRequestIdRef.current) {
                return; // Une recherche plus récente a pris le relais.
            }

            if (outcome.fellBack) {
                onNotify('warn', `Recherche via ${GEOCODING_PROVIDER_LABELS[outcome.usedProvider]} (le fournisseur principal a échoué${outcome.primaryError ? ` : ${outcome.primaryError}` : ''}).`);
            }

            if (outcome.results.length === 0) {
                setSearchResults([]);
                setShowSearchResults(false);
                onNotify('info', `Aucun résultat pour « ${query} ».`);
                return;
            }

            setSearchResults(outcome.results);

            if (outcome.results.length === 1) {
                setShowSearchResults(false);
                onGoToSearchResult(outcome.results[0]);
            } else {
                setShowSearchResults(true);
            }
        } catch (error) {
            if (requestId !== searchRequestIdRef.current) {
                return;
            }
            const message = error instanceof Error ? error.message : String(error);
            setSearchResults([]);
            setShowSearchResults(false);
            onNotify('error', `Échec de la recherche d'adresse : ${message}`);
        } finally {
            if (requestId === searchRequestIdRef.current) {
                setSearchLoading(false);
            }
        }
    }, [searchQuery, geocodingConfig, onNotify, onGoToSearchResult]);

    // Une cible externe (palette universelle) pré-remplit le champ et réinitialise
    // l'état de recherche pour que le bouton d'effacement retire le marqueur.
    React.useEffect(() => {
        if (!props.searchTarget) {
            return;
        }
        ++searchRequestIdRef.current;
        setSearchLoading(false);
        setSearchResults([]);
        setShowSearchResults(false);
        setSearchQuery(props.searchTarget.label);
    }, [props.searchTarget]);

    const handleSelectSearchResult = React.useCallback((result: GeocodingResult): void => {
        setShowSearchResults(false);
        onGoToSearchResult(result);
    }, [onGoToSearchResult]);

    const handleClearSearch = React.useCallback((): void => {
        searchRequestIdRef.current++;
        setSearchQuery('');
        setSearchResults([]);
        setShowSearchResults(false);
        setSearchLoading(false);
        onClearSearchResult();
    }, [onClearSearchResult]);

    // Ferme la liste de résultats lors d'un clic en dehors de la zone de recherche.
    React.useEffect(() => {
        if (!showSearchResults) {
            return;
        }
        const handleClickOutside = (event: MouseEvent) => {
            if (searchBoxRef.current && !searchBoxRef.current.contains(event.target as Node)) {
                setShowSearchResults(false);
            }
        };
        document.addEventListener('mousedown', handleClickOutside);
        return () => document.removeEventListener('mousedown', handleClickOutside);
    }, [showSearchResults]);

    // Panneau « Affichage » : popover natif lié au déclencheur via
    // popoverTarget (Escape, clic extérieur et second clic ferment),
    // positionné sous le déclencheur et borné au viewport.
    const settingsRef = React.useRef<HTMLDivElement>(null);
    const settingsButtonRef = React.useRef<HTMLButtonElement>(null);
    const settingsId = React.useId();
    React.useEffect(() => {
        const panel = settingsRef.current;
        if (!panel) {
            return;
        }
        const reposition = (): void => {
            const rect = settingsButtonRef.current?.getBoundingClientRect();
            if (!rect) {
                return;
            }
            const width = panel.offsetWidth;
            const height = panel.offsetHeight;
            const x = Math.max(8, Math.min(rect.right - width, window.innerWidth - width - 8));
            let y = rect.bottom + 4;
            if (y + height > window.innerHeight - 8 && rect.top - height - 4 > 8) {
                y = rect.top - height - 4;
            }
            panel.style.left = `${x}px`;
            panel.style.top = `${Math.max(8, Math.min(y, window.innerHeight - height - 8))}px`;
            panel.style.right = 'auto';
            panel.style.bottom = 'auto';
        };
        const handleToggle = (): void => {
            if (!panel.matches(':popover-open')) {
                return;
            }
            reposition();
            panel.querySelector('select')?.focus({ preventScroll: true });
        };
        const handleResize = (): void => {
            if (panel.matches(':popover-open')) {
                reposition();
            }
        };
        panel.addEventListener('toggle', handleToggle);
        window.addEventListener('resize', handleResize);
        return () => {
            panel.removeEventListener('toggle', handleToggle);
            window.removeEventListener('resize', handleResize);
        };
    }, []);

    const scaleLabels: Array<[number, string]> = [
        [0.5, 'Très petite'],
        [0.65, 'Petite'],
        [0.75, 'Normale'],
        [0.9, 'Grande'],
        [1.1, 'Très grande']
    ];

    return (
        <div className="geoapp-map-toolbar">
            {/* Recherche textuelle d'adresse / lieu */}
            <div className="geoapp-map-search" ref={searchBoxRef}>
                <form className="geoapp-map-search__form" onSubmit={handleSearchSubmit}>
                    <SearchInput
                        label="Rechercher une adresse ou un lieu"
                        className="geoapp-map-search__input"
                        value={searchQuery}
                        placeholder="Rechercher une adresse, un lieu…"
                        onChange={e => setSearchQuery(e.target.value)}
                        onFocus={() => {
                            if (searchResults.length > 1) {
                                setShowSearchResults(true);
                            }
                        }}
                    />
                    {searchQuery && (
                        <IconButton
                            icon="codicon-close"
                            label="Effacer la recherche"
                            onClick={handleClearSearch}
                        />
                    )}
                    <Button
                        variant="ghost"
                        type="submit"
                        disabled={searchLoading || !searchQuery.trim()}
                        title="Rechercher"
                        aria-label="Rechercher"
                    >
                        {searchLoading ? (
                            <span
                                className="geoapp-map-toolbar__spinner"
                                role="status"
                                aria-label="Recherche en cours"
                            />
                        ) : (
                            <span aria-hidden="true" className="codicon codicon-search" />
                        )}
                    </Button>
                </form>

                {showSearchResults && searchResults.length > 0 && (
                    <ul className="geoapp-map-search__results">
                        {searchResults.map((result, index) => (
                            <li key={`${result.provider}-${index}-${result.latitude}-${result.longitude}`}>
                                <button
                                    type="button"
                                    className="geoapp-map-search__result"
                                    onClick={() => handleSelectSearchResult(result)}
                                >
                                    {result.label}
                                </button>
                            </li>
                        ))}
                    </ul>
                )}
            </div>

            <MapExplorerTools
                currentProvider={props.currentProvider}
                hasThunderforestKey={props.hasThunderforestKey}
                onProviderChange={props.onProviderChange}
                geocaches={props.geocaches}
                visibleCount={props.visibleCount}
                filter={props.filter}
                onFilterChange={props.onFilterChange}
                onFitVisible={props.onFitVisible}
                foundGeocacheDisplayMode={props.foundGeocacheDisplayMode}
            />
            {props.areaSelection}

            {/* Bascule : géocaches voisines */}
            <Button
                variant="ghost"
                aria-pressed={props.showNearbyGeocaches}
                disabled={props.nearbyDisabled}
                onClick={() => props.onNearbyToggle(!props.showNearbyGeocaches)}
                title="Géocaches voisines (5 km)"
                aria-label="Géocaches voisines (5 km)"
            >
                <span aria-hidden="true" className="codicon codicon-location" />
                <span className="geoapp-map-toolbar__label">Voisines</span>
                {props.nearbyLoading && (
                    <span
                        className="geoapp-map-toolbar__spinner"
                        role="status"
                        aria-label="Chargement des géocaches voisines"
                    />
                )}
            </Button>

            {/* Bascule : zones d'exclusion */}
            <Button
                variant="ghost"
                aria-pressed={props.showExclusionZones}
                onClick={() => props.onExclusionToggle(!props.showExclusionZones)}
                title="Zones d'exclusion (161 m)"
                aria-label="Zones d'exclusion (161 m)"
            >
                <span aria-hidden="true" className="codicon codicon-circle-large" />
                <span className="geoapp-map-toolbar__label">Exclusions</span>
            </Button>

            {/* Réglages rares regroupés dans un panneau flottant */}
            <Button
                variant="ghost"
                ref={settingsButtonRef}
                popoverTarget={settingsId}
                title="Réglages d'affichage (trouvées, taille, intitulés, regroupement)"
                aria-label="Affichage de la carte"
            >
                <span aria-hidden="true" className="codicon codicon-settings-gear" />
                <span className="geoapp-map-toolbar__label">Affichage</span>
            </Button>

            <div id={settingsId} popover="auto" ref={settingsRef} className="geoapp-map-settings" role="group" aria-label="Affichage de la carte">
                <div className="geoapp-map-settings__title">Affichage de la carte</div>
                <label className="geoapp-map-settings__row">
                    <span>Trouvées</span>
                    <select
                        className="geo-ui-field"
                        value={props.foundGeocacheDisplayMode}
                        onChange={e => props.onFoundDisplayModeChange(e.target.value as FoundGeocacheDisplayMode)}
                    >
                        <option value="transparent">Transparentes</option>
                        <option value="hidden">Masquées</option>
                        <option value="found-icon">Icône Found it</option>
                    </select>
                </label>
                <label className="geoapp-map-settings__row">
                    <span>Taille des icônes</span>
                    <select
                        className="geo-ui-field"
                        value={props.geocacheIconScale}
                        onChange={e => props.onIconScaleChange(Number(e.target.value))}
                    >
                        {scaleLabels.map(([value, label]) => (
                            <option key={value} value={value}>{label}</option>
                        ))}
                    </select>
                </label>
                <label className="geoapp-map-settings__row">
                    <span>Intitulés</span>
                    <select
                        className="geo-ui-field"
                        value={props.labelMode}
                        onChange={e => props.onLabelModeChange(e.target.value as MapLabelMode)}
                    >
                        <option value="none">Masqués</option>
                        <option value="geocaches">Caches</option>
                        <option value="waypoints">Waypoints</option>
                        <option value="all">Caches + WP</option>
                    </select>
                </label>
                <label className="geoapp-map-settings__row">
                    <span>Regroupement</span>
                    <select
                        className="geo-ui-field"
                        value={props.clusteringMode}
                        onChange={e => props.onClusteringModeChange(e.target.value as ClusteringMode)}
                    >
                        <option value="auto">Automatique</option>
                        <option value="always">Toujours</option>
                        <option value="never">Jamais</option>
                    </select>
                </label>
            </div>

            {/* Déplacement / agrandissement, alignés à droite */}
            {presentation && (
                <div className="geoapp-map-toolbar__presentation">
                    <IconButton
                        icon={presentation.area === 'main' ? 'codicon-layout-panel' : 'codicon-layout-centered'}
                        label={presentation.area === 'main' ? 'Déplacer vers le panneau inférieur' : 'Déplacer vers la zone principale'}
                        onClick={presentation.onMove}
                    />
                    <IconButton
                        icon={presentation.maximized ? 'codicon-screen-normal' : 'codicon-screen-full'}
                        label={presentation.maximized ? 'Restaurer la disposition' : 'Agrandir la carte'}
                        aria-pressed={presentation.maximized}
                        onClick={presentation.onMaximize}
                    />
                </div>
            )}
        </div>
    );
};
