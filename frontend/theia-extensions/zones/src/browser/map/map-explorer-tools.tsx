import * as React from 'react';
import { Button } from 'geoapp-ui';
import { TILE_PROVIDERS } from './map-tile-providers';
import { EMPTY_MAP_FILTER, MapFilter, isEmptyMapFilter, MAP_BADGE_LEGEND } from './map-exploration';
import type { MapGeocache } from './map-layer-manager';
import type { FoundGeocacheDisplayMode } from './map-geocache-style-sprite';

export interface MapExplorerToolsProps {
    currentProvider: string;
    /** Une clé Thunderforest est configurée (le fond « cycle » est alors proposé). */
    hasThunderforestKey: boolean;
    onProviderChange: (providerId: string) => void;

    /** Ensemble complet (non filtré) des caches de cette carte. */
    geocaches: MapGeocache[];
    /** Nombre de caches visibles après filtrage. */
    visibleCount: number;
    filter: MapFilter;
    onFilterChange: (filter: MapFilter) => void;
    /** Cadrage explicite sur les résultats visibles. */
    onFitVisible: () => void;
    /** Réglage « Trouvées » du panneau Affichage (pour expliquer le masquage). */
    foundGeocacheDisplayMode?: FoundGeocacheDisplayMode;
}

const STATE_OPTIONS: Array<{ value: MapFilter['state']; label: string }> = [
    { value: 'all', label: 'Toutes' },
    { value: 'unfound', label: 'Non trouvées' },
    { value: 'found', label: '✓ Trouvées' },
    { value: 'solved', label: 'S Résolues' },
    { value: 'progress', label: '… En cours de résolution' },
    { value: 'corrected', label: '◎ Corrigées' },
    { value: 'disabled', label: '! Désactivées' },
    { value: 'archived', label: '× Archivées' }
];

/**
 * Positionne un popover natif sous son déclencheur, borné dans le viewport,
 * et le repositionne au redimensionnement / au scroll de la fenêtre. Partagé
 * avec l'en-tête des tableaux de zones (réglage « Ouverture des cartes »).
 */
export function useAnchoredPopover(
    panelRef: React.RefObject<HTMLDivElement>,
    buttonRef: React.RefObject<HTMLButtonElement>,
    focusSelector: string
): void {
    React.useEffect(() => {
        const panel = panelRef.current;
        if (!panel) {
            return;
        }
        const reposition = (): void => {
            const rect = buttonRef.current?.getBoundingClientRect();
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
            if (panel.matches(':popover-open')) {
                reposition();
                const target = panel.querySelector<HTMLElement>(focusSelector);
                target?.focus({ preventScroll: true });
            } else {
                // Le popover natif rend le focus à l'invocateur ; on le fait
                // explicitement pour les fermetures par code (hidePopover).
                buttonRef.current?.focus({ preventScroll: true });
            }
        };
        const handleKeydown = (event: KeyboardEvent): void => {
            if (event.key === 'Escape' && panel.matches(':popover-open')) {
                event.stopPropagation();
                panel.hidePopover();
                buttonRef.current?.focus({ preventScroll: true });
            }
        };
        document.addEventListener('keydown', handleKeydown, true);
        const handleReposition = (): void => {
            if (panel.matches(':popover-open')) {
                reposition();
            }
        };
        // Le contenu peut grandir après l'ouverture (résultats d'atelier…) :
        // on recale le panneau dans le viewport.
        const observer = new ResizeObserver(handleReposition);
        observer.observe(panel);
        panel.addEventListener('toggle', handleToggle);
        window.addEventListener('resize', handleReposition);
        window.addEventListener('scroll', handleReposition, true);
        return () => {
            observer.disconnect();
            panel.removeEventListener('toggle', handleToggle);
            document.removeEventListener('keydown', handleKeydown, true);
            window.removeEventListener('resize', handleReposition);
            window.removeEventListener('scroll', handleReposition, true);
        };
    }, [panelRef, buttonRef, focusSelector]);
}

/**
 * Panneaux « Fonds » (choix du fond de carte illustré) et « Filtrer »
 * (recherche locale, type, état, cadrage des résultats) de la barre d'outils.
 */
export const MapExplorerTools: React.FC<MapExplorerToolsProps> = props => {
    const { geocaches, visibleCount, filter, onFilterChange, onFitVisible } = props;

    const fondsRef = React.useRef<HTMLDivElement>(null);
    const fondsButtonRef = React.useRef<HTMLButtonElement>(null);
    const fondsId = React.useId();
    useAnchoredPopover(fondsRef, fondsButtonRef, `[data-provider="${props.currentProvider}"]`);

    const filterRef = React.useRef<HTMLDivElement>(null);
    const filterButtonRef = React.useRef<HTMLButtonElement>(null);
    const filterId = React.useId();
    useAnchoredPopover(filterRef, filterButtonRef, 'input[type="search"]');

    const providers = TILE_PROVIDERS.filter(provider =>
        !provider.requiresApiKey
        || props.hasThunderforestKey
        || provider.id === props.currentProvider);
    const activeProvider = providers.find(provider => provider.id === props.currentProvider);

    const types = React.useMemo(() => {
        const seen = new Set<string>();
        for (const gc of geocaches) {
            if (gc.cache_type) {
                seen.add(gc.cache_type);
            }
        }
        return [...seen].sort((a, b) => a.localeCompare(b, 'fr'));
    }, [geocaches]);

    const filterActive = !isEmptyMapFilter(filter);
    const foundHidden = props.foundGeocacheDisplayMode === 'hidden';
    const set = (patch: Partial<MapFilter>): void => onFilterChange({ ...filter, ...patch });

    const closeFilterPanel = (): void => {
        filterRef.current?.hidePopover();
    };

    return (
        <React.Fragment>
            {/* Fond de carte */}
            <Button
                variant="ghost"
                ref={fondsButtonRef}
                popoverTarget={fondsId}
                title="Choisir le fond de carte"
                aria-label="Fonds de carte"
            >
                <span aria-hidden="true" className="codicon codicon-layers" />
                <span className="geoapp-map-toolbar__label">
                    Fonds{activeProvider ? ` · ${activeProvider.name}` : ''}
                </span>
                {activeProvider && (
                    <span
                        aria-hidden="true"
                        className={`geoapp-map-swatch geoapp-map-swatch--${activeProvider.id} geoapp-map-swatch--mini`}
                    />
                )}
            </Button>

            <div id={fondsId} popover="auto" ref={fondsRef} className="geoapp-map-explorer" role="group" aria-label="Fonds de carte">
                <div className="geoapp-map-explorer__title">Fonds de carte</div>
                <div className="geoapp-map-explorer__provider-grid">
                    {providers.map(provider => (
                        <button
                            key={provider.id}
                            type="button"
                            data-provider={provider.id}
                            className="geoapp-map-explorer__provider"
                            aria-pressed={provider.id === props.currentProvider}
                            onClick={() => {
                                props.onProviderChange(provider.id);
                                fondsRef.current?.hidePopover();
                            }}
                        >
                            <span aria-hidden="true" className={`geoapp-map-swatch geoapp-map-swatch--${provider.id}`} />
                            <span className="geoapp-map-explorer__provider-name">{provider.name}</span>
                            {provider.id === props.currentProvider && (
                                <span aria-hidden="true" className="codicon codicon-check geoapp-map-explorer__provider-check" />
                            )}
                        </button>
                    ))}
                </div>
            </div>

            {/* Filtre d'exploration */}
            <Button
                variant="ghost"
                ref={filterButtonRef}
                popoverTarget={filterId}
                title="Filtrer les caches affichées"
                aria-label="Filtrer les caches de la carte"
                aria-pressed={filterActive}
                disabled={geocaches.length === 0}
            >
                <span aria-hidden="true" className="codicon codicon-filter" />
                <span className="geoapp-map-toolbar__label">Filtrer</span>
                {geocaches.length > 0 && (
                    <span className={`geoapp-map-toolbar__counter${filterActive ? ' is-active' : ''}`}>
                        {visibleCount}/{geocaches.length}
                    </span>
                )}
            </Button>

            <div id={filterId} popover="auto" ref={filterRef} className="geoapp-map-explorer" role="group" aria-label="Filtrer les caches">
                <div className="geoapp-map-explorer__title">
                    Filtrer les caches
                    <span className="geoapp-map-explorer__scope">Caches de la carte · hors voisines</span>
                </div>
                <input
                    type="search"
                    className="geo-ui-field geoapp-map-explorer__search"
                    placeholder="Nom ou code GC…"
                    aria-label="Filtrer par nom ou code"
                    value={filter.query}
                    onChange={event => set({ query: event.target.value })}
                />
                <label className="geoapp-map-explorer__row">
                    <span>Type</span>
                    <select
                        className="geo-ui-field"
                        value={filter.type}
                        onChange={event => set({ type: event.target.value })}
                    >
                        <option value="">Tous</option>
                        {types.map(type => (
                            <option key={type} value={type}>{type}</option>
                        ))}
                    </select>
                </label>
                <label className="geoapp-map-explorer__row">
                    <span>État</span>
                    <select
                        className="geo-ui-field"
                        value={filter.state}
                        onChange={event => set({ state: event.target.value as MapFilter['state'] })}
                    >
                        {STATE_OPTIONS.map(option => (
                            <option
                                key={option.value}
                                value={option.value}
                                disabled={foundHidden && option.value === 'found'}
                            >
                                {option.label}
                            </option>
                        ))}
                    </select>
                </label>
                {foundHidden && (
                    <div className="geoapp-map-explorer__hint">
                        Les caches trouvées sont masquées (réglage « Trouvées » dans Affichage) : le filtre « Trouvées » est sans effet.
                    </div>
                )}
                <div className="geoapp-map-explorer__result" role="status">
                    {visibleCount === 0
                        ? 'Aucune cache ne correspond'
                        : `${visibleCount} cache${visibleCount > 1 ? 's' : ''} sur ${geocaches.length}`}
                </div>
                <div className="geoapp-map-explorer__actions">
                    <button
                        type="button"
                        className="theia-button"
                        disabled={visibleCount === 0}
                        onClick={() => {
                            onFitVisible();
                            closeFilterPanel();
                        }}
                    >
                        Cadrer les résultats
                    </button>
                    <button
                        type="button"
                        className="theia-button secondary"
                        disabled={!filterActive}
                        onClick={() => onFilterChange(EMPTY_MAP_FILTER)}
                    >
                        Réinitialiser
                    </button>
                </div>
                <details className="geoapp-map-explorer__legend">
                    <summary>Légende des pastilles</summary>
                    <ul>
                        {MAP_BADGE_LEGEND.map(badge => (
                            <li key={badge.label}>
                                <span
                                    aria-hidden="true"
                                    className="geoapp-map-explorer__legend-symbol"
                                    style={{ backgroundColor: badge.color }}
                                >
                                    {badge.symbol}
                                </span>
                                {badge.label}
                            </li>
                        ))}
                    </ul>
                </details>
            </div>
        </React.Fragment>
    );
};

