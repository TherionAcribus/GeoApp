import * as React from 'react';
import { TILE_PROVIDERS } from './map-tile-providers';
import { MapLabelMode, ClusteringMode } from './map-layer-manager';
import { FoundGeocacheDisplayMode } from './map-geocache-style-sprite';
import {
    geocodeAddress,
    GeocodingConfig,
    GeocodingResult,
    GEOCODING_PROVIDER_LABELS
} from './map-geocoding';
import { MapNotifyKind } from './map-view';

export interface MapToolbarProps {
    /** Configuration du géocodage (fournisseur, clé, fallback, langue). */
    geocodingConfig: GeocodingConfig;
    onNotify: (kind: MapNotifyKind, message: string) => void;
    /** Centrage/zoom de la carte sur un résultat + affichage du marqueur. */
    onGoToSearchResult: (result: GeocodingResult) => void;
    /** Effacement du marqueur de recherche sur la carte. */
    onClearSearchResult: () => void;

    currentProvider: string;
    /** Une clé Thunderforest est configurée (le fond « cycle » est alors proposé). */
    hasThunderforestKey: boolean;
    onProviderChange: (event: React.ChangeEvent<HTMLSelectElement>) => void;

    showNearbyGeocaches: boolean;
    nearbyDisabled: boolean;
    nearbyLoading: boolean;
    onNearbyToggle: (checked: boolean) => void;

    showExclusionZones: boolean;
    onExclusionToggle: (checked: boolean) => void;

    foundGeocacheDisplayMode: FoundGeocacheDisplayMode;
    onFoundDisplayModeChange: (event: React.ChangeEvent<HTMLSelectElement>) => void;

    geocacheIconScale: number;
    onIconScaleChange: (event: React.ChangeEvent<HTMLSelectElement>) => void;

    labelMode: MapLabelMode;
    onLabelModeChange: (event: React.ChangeEvent<HTMLSelectElement>) => void;

    clusteringMode: ClusteringMode;
    onClusteringModeChange: (event: React.ChangeEvent<HTMLSelectElement>) => void;
}

/**
 * Barre d'outils de la carte : recherche textuelle d'adresse/lieu (autonome,
 * l'état de recherche vit ici) et réglages d'affichage.
 */
export const MapToolbar: React.FC<MapToolbarProps> = props => {
    const {
        geocodingConfig,
        onNotify,
        onGoToSearchResult,
        onClearSearchResult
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

    return (
        <div className="geoapp-map-toolbar">
            {/* Recherche textuelle d'adresse / lieu */}
            <div className="geoapp-map-search" ref={searchBoxRef}>
                <form className="geoapp-map-search__form" onSubmit={handleSearchSubmit}>
                    <input
                        type="text"
                        className="geoapp-map-search__input"
                        value={searchQuery}
                        placeholder="Rechercher une adresse, un lieu…"
                        onChange={e => setSearchQuery(e.target.value)}
                        onFocus={() => {
                            if (searchResults.length > 1) {
                                setShowSearchResults(true);
                            }
                        }}
                        aria-label="Rechercher une adresse ou un lieu"
                    />
                    {searchQuery && (
                        <button
                            type="button"
                            className="geoapp-map-search__clear"
                            onClick={handleClearSearch}
                            title="Effacer la recherche"
                            aria-label="Effacer la recherche"
                        >
                            ×
                        </button>
                    )}
                    <button
                        type="submit"
                        className="geoapp-map-search__button"
                        disabled={searchLoading || !searchQuery.trim()}
                        title="Rechercher"
                    >
                        {searchLoading ? (
                            <span
                                className="geoapp-map-toolbar__spinner"
                                role="status"
                                aria-label="Recherche en cours"
                            />
                        ) : (
                            '🔍'
                        )}
                    </button>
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

            <label>
                Fond de cartes:
                <select value={props.currentProvider} onChange={props.onProviderChange}>
                    {TILE_PROVIDERS
                        // Les fonds exigeant une clé API (Thunderforest) sont
                        // masqués tant qu'aucune clé n'est configurée, sauf
                        // s'il s'agit du fond actuellement actif.
                        .filter(provider =>
                            !provider.requiresApiKey
                            || props.hasThunderforestKey
                            || provider.id === props.currentProvider)
                        .map(provider => (
                            <option key={provider.id} value={provider.id}>
                                {provider.name}
                            </option>
                        ))}
                </select>
            </label>

            {/* Bouton pour afficher/masquer les géocaches voisines */}
            <label>
                <input
                    type="checkbox"
                    checked={props.showNearbyGeocaches}
                    onChange={e => props.onNearbyToggle(e.target.checked)}
                    disabled={props.nearbyDisabled}
                />
                Géocaches voisines (5km)
                {props.nearbyLoading && (
                    <span
                        className="geoapp-map-toolbar__spinner"
                        role="status"
                        aria-label="Chargement des géocaches voisines"
                        title="Chargement…"
                    />
                )}
            </label>

            {/* Bouton pour afficher/masquer les zones d'exclusion */}
            <label>
                <input
                    type="checkbox"
                    checked={props.showExclusionZones}
                    onChange={e => props.onExclusionToggle(e.target.checked)}
                />
                Zones d'exclusion (161m)
            </label>

            <label>
                Trouvées:
                <select value={props.foundGeocacheDisplayMode} onChange={props.onFoundDisplayModeChange}>
                    <option value="transparent">Transparentes</option>
                    <option value="hidden">Masquées</option>
                    <option value="found-icon">Icône Found it</option>
                </select>
            </label>

            <label>
                Taille icônes:
                <select value={props.geocacheIconScale} onChange={props.onIconScaleChange}>
                    <option value={0.5}>Très petite</option>
                    <option value={0.65}>Petite</option>
                    <option value={0.75}>Normale</option>
                    <option value={0.9}>Grande</option>
                    <option value={1.1}>Très grande</option>
                </select>
            </label>

            <label>
                Intitulés:
                <select value={props.labelMode} onChange={props.onLabelModeChange}>
                    <option value="none">Masqués</option>
                    <option value="geocaches">Caches</option>
                    <option value="waypoints">Waypoints</option>
                    <option value="all">Caches + WP</option>
                </select>
            </label>

            <label>
                Regroupement:
                <select
                    value={props.clusteringMode}
                    onChange={props.onClusteringModeChange}
                    title="Regroupe les géocaches proches en grappes (clusters)"
                >
                    <option value="auto">Automatique</option>
                    <option value="always">Toujours</option>
                    <option value="never">Jamais</option>
                </select>
            </label>
        </div>
    );
};
