import * as React from 'react';
import { TILE_PROVIDERS } from './map-tile-providers';
import { MapLabelMode, ClusteringMode } from './map-layer-manager';
import { FoundGeocacheDisplayMode } from './map-geocache-style-sprite';
import { ContextMenu, ContextMenuItem } from '../context-menu';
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
    onFoundDisplayModeChange: (value: FoundGeocacheDisplayMode) => void;

    geocacheIconScale: number;
    onIconScaleChange: (value: number) => void;

    labelMode: MapLabelMode;
    onLabelModeChange: (value: MapLabelMode) => void;

    clusteringMode: ClusteringMode;
    onClusteringModeChange: (value: ClusteringMode) => void;
}

/**
 * Barre d'outils de la carte : recherche textuelle d'adresse/lieu (autonome,
 * l'état de recherche vit ici), bascules d'usage courant et menu « Affichage »
 * pour les réglages rares (trouvées, taille des icônes, intitulés, regroupement).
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

    // Menu « Affichage » : réglages rares, avec la valeur active cochée dans chaque sous-menu.
    const [displayMenu, setDisplayMenu] = React.useState<{ x: number; y: number } | null>(null);

    const scaleLabels: Array<[number, string]> = [
        [0.5, 'Très petite'],
        [0.65, 'Petite'],
        [0.75, 'Normale'],
        [0.9, 'Grande'],
        [1.1, 'Très grande']
    ];
    const displayMenuItems: ContextMenuItem[] = [
        {
            label: 'Trouvées',
            icon: '✅',
            submenu: ([
                ['transparent', 'Transparentes'],
                ['hidden', 'Masquées'],
                ['found-icon', 'Icône Found it']
            ] as Array<[FoundGeocacheDisplayMode, string]>).map(([value, label]) => ({
                label,
                checked: props.foundGeocacheDisplayMode === value,
                action: () => props.onFoundDisplayModeChange(value)
            }))
        },
        {
            label: 'Taille des icônes',
            icon: '📏',
            submenu: scaleLabels.map(([value, label]) => ({
                label,
                checked: props.geocacheIconScale === value,
                action: () => props.onIconScaleChange(value)
            }))
        },
        {
            label: 'Intitulés',
            icon: '🏷️',
            submenu: ([
                ['none', 'Masqués'],
                ['geocaches', 'Caches'],
                ['waypoints', 'Waypoints'],
                ['all', 'Caches + WP']
            ] as Array<[MapLabelMode, string]>).map(([value, label]) => ({
                label,
                checked: props.labelMode === value,
                action: () => props.onLabelModeChange(value)
            }))
        },
        {
            label: 'Regroupement (clusters)',
            icon: '🧩',
            submenu: ([
                ['auto', 'Automatique'],
                ['always', 'Toujours'],
                ['never', 'Jamais']
            ] as Array<[ClusteringMode, string]>).map(([value, label]) => ({
                label,
                checked: props.clusteringMode === value,
                action: () => props.onClusteringModeChange(value)
            }))
        }
    ];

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

            {/* Réglages rares regroupés dans un menu déroulant */}
            <button
                type="button"
                className="geoapp-map-toolbar__display-button"
                title="Réglages d'affichage (trouvées, taille, intitulés, regroupement)"
                onClick={event => {
                    const rect = event.currentTarget.getBoundingClientRect();
                    setDisplayMenu({ x: rect.left, y: rect.bottom + 2 });
                }}
            >
                ⚙️ Affichage
            </button>

            {displayMenu && (
                <ContextMenu
                    items={displayMenuItems}
                    x={displayMenu.x}
                    y={displayMenu.y}
                    onClose={() => setDisplayMenu(null)}
                />
            )}
        </div>
    );
};
