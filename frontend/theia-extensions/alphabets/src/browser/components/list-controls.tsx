/**
 * Contrôles de recherche, filtres rapides et exemples de la liste d'alphabets.
 * Ces composants sont volontairement sans état métier : ils remontent chaque
 * intention au widget via des callbacks.
 */
import * as React from '@theia/core/shared/react';
import {
    AlphabetCapabilityFilter,
    AlphabetExampleOption,
    AlphabetFamilyFilter,
    AlphabetFamilyFilterOption,
    AlphabetPreviewMode,
    AlphabetScopeFilter,
    AlphabetViewMode
} from './list-types';

export interface SearchHeaderProps {
    searchQuery: string;
    searchBusy: boolean;
    displayedCount: number;
    includesCistercianTool: boolean;
    filtersExpanded: boolean;
    activeFilterCount: number;
    searchInName: boolean;
    searchInTags: boolean;
    searchInReadme: boolean;
    quickFilters?: React.ReactNode;
    onSearchQueryChange: (value: string) => void;
    onSearchEnter: () => void;
    onClearSearch: () => void;
    onRefresh: () => void;
    onToggleFilters: () => void;
    onSearchInNameChange: (checked: boolean) => void;
    onSearchInTagsChange: (checked: boolean) => void;
    onSearchInReadmeChange: (checked: boolean) => void;
}

interface FiltersToggleProps {
    expanded: boolean;
    activeFilterCount: number;
    onToggle: () => void;
}

/**
 * Bouton repliable regroupant options de recherche, filtres rapides et
 * contrôles d'exemples : évite que l'en-tête « mange » tout le panneau avant
 * la première entrée de la liste.
 */
const FiltersToggle: React.FC<FiltersToggleProps> = ({ expanded, activeFilterCount, onToggle }) => (
    <button
        type='button'
        onClick={onToggle}
        aria-expanded={expanded}
        className='alpha-btn alpha-btn--outline alpha-filters-toggle'
    >
        <span className='alpha-filters-toggle__label'>
            <i
                className={`fa fa-chevron-${expanded ? 'down' : 'right'} alpha-filters-toggle__icon`}
                aria-hidden='true'
            ></i>
            Filtres et affichage
        </span>
        {activeFilterCount > 0 && (
            <span className='alpha-filters-toggle__count'>
                {activeFilterCount}
            </span>
        )}
    </button>
);

interface SearchFieldOptionsProps {
    searchInName: boolean;
    searchInTags: boolean;
    searchInReadme: boolean;
    onSearchInNameChange: (checked: boolean) => void;
    onSearchInTagsChange: (checked: boolean) => void;
    onSearchInReadmeChange: (checked: boolean) => void;
}

const SearchFieldOptions: React.FC<SearchFieldOptionsProps> = ({
    searchInName,
    searchInTags,
    searchInReadme,
    onSearchInNameChange,
    onSearchInTagsChange,
    onSearchInReadmeChange
}) => (
    <div className='alpha-search-options'>
        <label className='alpha-checkbox-label'>
            <input
                type='checkbox'
                checked={searchInName}
                onChange={event => onSearchInNameChange(event.target.checked)}
                className='alpha-checkbox-input'
            />
            Nom & Description
        </label>
        <label className='alpha-checkbox-label'>
            <input
                type='checkbox'
                checked={searchInTags}
                onChange={event => onSearchInTagsChange(event.target.checked)}
                className='alpha-checkbox-input'
            />
            Tags
        </label>
        <label className='alpha-checkbox-label'>
            <input
                type='checkbox'
                checked={searchInReadme}
                onChange={event => onSearchInReadmeChange(event.target.checked)}
                className='alpha-checkbox-input'
            />
            Description longue (README)
        </label>
    </div>
);

/**
 * En-tête de recherche de la liste, avec compteur et panneau repliable.
 */
export const SearchHeader: React.FC<SearchHeaderProps> = ({
    searchQuery,
    searchBusy,
    displayedCount,
    includesCistercianTool,
    filtersExpanded,
    activeFilterCount,
    searchInName,
    searchInTags,
    searchInReadme,
    quickFilters,
    onSearchQueryChange,
    onSearchEnter,
    onClearSearch,
    onRefresh,
    onToggleFilters,
    onSearchInNameChange,
    onSearchInTagsChange,
    onSearchInReadmeChange
}) => (
    <div className='alpha-list-header'>
        <div className='alpha-search-row'>
            <input
                type='text'
                placeholder='Rechercher...'
                value={searchQuery}
                onChange={event => onSearchQueryChange(event.target.value)}
                onKeyDown={event => {
                    if (event.key === 'Enter') {
                        onSearchEnter();
                    }
                }}
                className='alpha-input alpha-input--search'
            />
            {searchQuery && (
                <button
                    type='button'
                    onClick={onClearSearch}
                    title='Effacer la recherche'
                    aria-label='Effacer la recherche'
                    className='alpha-btn alpha-btn--primary alpha-search-action'
                >
                    <i className='fa fa-times' aria-hidden='true'></i>
                </button>
            )}
            <button
                type='button'
                onClick={onRefresh}
                disabled={searchBusy}
                title={searchBusy ? 'Chargement en cours...' : 'Actualiser'}
                aria-label={searchBusy ? 'Chargement en cours' : 'Actualiser'}
                className='alpha-btn alpha-btn--primary alpha-search-action'
            >
                <i className={`fa ${searchBusy ? 'fa-spinner fa-spin' : 'fa-refresh'}`} aria-hidden='true'></i>
            </button>
        </div>

        <div className='alpha-list-count'>
            {displayedCount} alphabet(s) disponible(s){includesCistercianTool ? ' + 1 outil' : ''}
        </div>

        <FiltersToggle
            expanded={filtersExpanded}
            activeFilterCount={activeFilterCount}
            onToggle={onToggleFilters}
        />

        {filtersExpanded && (
            <div className='alpha-search-panel'>
                <SearchFieldOptions
                    searchInName={searchInName}
                    searchInTags={searchInTags}
                    searchInReadme={searchInReadme}
                    onSearchInNameChange={onSearchInNameChange}
                    onSearchInTagsChange={onSearchInTagsChange}
                    onSearchInReadmeChange={onSearchInReadmeChange}
                />
                {quickFilters}
            </div>
        )}
    </div>
);

export interface QuickFiltersProps {
    scopeFilter: AlphabetScopeFilter;
    familyFilter: AlphabetFamilyFilter;
    capabilityFilter: AlphabetCapabilityFilter;
    viewMode: AlphabetViewMode;
    previewMode: AlphabetPreviewMode;
    showExamples: boolean;
    favoriteCount: number;
    recentCount: number;
    familyFilters: AlphabetFamilyFilterOption[];
    onScopeFilterChange: (value: AlphabetScopeFilter) => void;
    onFamilyFilterChange: (value: AlphabetFamilyFilter) => void;
    onCapabilityFilterChange: (value: AlphabetCapabilityFilter) => void;
    onViewModeChange: (value: AlphabetViewMode) => void;
    onPreviewModeChange: (value: AlphabetPreviewMode) => void;
}

interface FilterButtonProps {
    label: string;
    active: boolean;
    onClick: () => void;
}

const FilterButton: React.FC<FilterButtonProps> = ({ label, active, onClick }) => (
    <button
        type='button'
        onClick={onClick}
        aria-pressed={active}
        className={`alpha-btn alpha-btn--outline alpha-filter-button${active ? ' alpha-btn--active' : ''}`}
    >
        {label}
    </button>
);

/**
 * Filtres rapides de la liste : portée, famille, contenu et densité.
 */
export const QuickFilters: React.FC<QuickFiltersProps> = ({
    scopeFilter,
    familyFilter,
    capabilityFilter,
    viewMode,
    previewMode,
    showExamples,
    favoriteCount,
    recentCount,
    familyFilters,
    onScopeFilterChange,
    onFamilyFilterChange,
    onCapabilityFilterChange,
    onViewModeChange,
    onPreviewModeChange
}) => (
    <div className='alpha-quick-filters'>
        <div className='alpha-filter-row'>
            <FilterButton
                label='Tous'
                active={scopeFilter === 'all'}
                onClick={() => onScopeFilterChange('all')}
            />
            <FilterButton
                label={`Favoris (${favoriteCount})`}
                active={scopeFilter === 'favorites'}
                onClick={() => onScopeFilterChange('favorites')}
            />
            <FilterButton
                label={`Récents (${recentCount})`}
                active={scopeFilter === 'recent'}
                onClick={() => onScopeFilterChange('recent')}
            />
        </div>
        <div className='alpha-filter-row'>
            {familyFilters.map(filter => (
                <FilterButton
                    key={filter.id}
                    label={filter.label}
                    active={familyFilter === filter.id}
                    onClick={() => onFamilyFilterChange(filter.id)}
                />
            ))}
        </div>
        <div className='alpha-filter-row'>
            <FilterButton
                label='Tout contenu'
                active={capabilityFilter === 'all'}
                onClick={() => onCapabilityFilterChange('all')}
            />
            <FilterButton
                label='Lettres'
                active={capabilityFilter === 'letters'}
                onClick={() => onCapabilityFilterChange('letters')}
            />
            <FilterButton
                label='Chiffres'
                active={capabilityFilter === 'numbers'}
                onClick={() => onCapabilityFilterChange('numbers')}
            />
            <FilterButton
                label='Spéciaux'
                active={capabilityFilter === 'special'}
                onClick={() => onCapabilityFilterChange('special')}
            />
        </div>
        <div className='alpha-filter-row alpha-filter-row--selects'>
            <select
                value={viewMode}
                onChange={event => onViewModeChange(event.target.value === 'compact' ? 'compact' : 'detailed')}
                title='Densité de la liste'
                aria-label='Densité de la liste'
                className='alpha-input alpha-input--select'
            >
                <option value='detailed'>Vue détaillée</option>
                <option value='compact'>Vue compacte</option>
            </select>
            <select
                value={previewMode}
                onChange={event => onPreviewModeChange(event.target.value === 'always' ? 'always' : 'hover')}
                disabled={!showExamples}
                title='Chargement des exemples'
                aria-label='Chargement des exemples'
                className='alpha-input alpha-input--select'
            >
                <option value='hover'>Prévisualisation au survol</option>
                <option value='always'>Prévisualisation partout</option>
            </select>
        </div>
    </div>
);

export interface ExampleControlsProps {
    showExamples: boolean;
    exampleTextOption: string;
    customExampleText: string;
    fontSize: number;
    presetOptions: AlphabetExampleOption[];
    onShowExamplesChange: (show: boolean) => void;
    onExampleTextOptionChange: (value: string) => void;
    onCustomExampleTextChange: (value: string) => void;
    onFontSizeChange: (value: number) => void;
}

/**
 * Contrôles d'exemple (texte, taille, affichage).
 */
export const ExampleControls: React.FC<ExampleControlsProps> = ({
    showExamples,
    exampleTextOption,
    customExampleText,
    fontSize,
    presetOptions,
    onShowExamplesChange,
    onExampleTextOptionChange,
    onCustomExampleTextChange,
    onFontSizeChange
}) => {
    const showCustomInput = showExamples && exampleTextOption === 'custom';
    const controlsDisabled = !showExamples;

    return (
        <div className='alpha-example-controls'>
            <div className='alpha-example-controls__header'>
                <span className='alpha-example-controls__title'>Exemples :</span>
                <select
                    value={showExamples ? 'true' : 'false'}
                    onChange={event => onShowExamplesChange(event.target.value === 'true')}
                    className='alpha-input alpha-input--control'
                >
                    <option value='false'>Masquer</option>
                    <option value='true'>Afficher</option>
                </select>
            </div>

            <div className='alpha-example-controls__rows'>
                <div className={`alpha-example-row${controlsDisabled ? ' alpha-example-row--disabled' : ''}`}>
                    <span className='alpha-example-row__label'>Texte :</span>
                    <select
                        value={exampleTextOption}
                        onChange={event => onExampleTextOptionChange(event.target.value)}
                        disabled={controlsDisabled}
                        className='alpha-input alpha-input--control alpha-input--grow'
                    >
                        {presetOptions.map(option => (
                            <option key={option.value} value={option.value}>
                                {option.label}
                            </option>
                        ))}
                        <option value='custom'>Personnalisé</option>
                    </select>
                </div>

                {showCustomInput && (
                    <div className='alpha-example-row'>
                        <span className='alpha-example-row__label'>Texte perso :</span>
                        <input
                            type='text'
                            value={customExampleText}
                            onChange={event => onCustomExampleTextChange(event.target.value)}
                            placeholder='Saisissez votre texte...'
                            className='alpha-input alpha-input--control alpha-input--grow'
                        />
                    </div>
                )}

                <div className={`alpha-example-row${controlsDisabled ? ' alpha-example-row--disabled' : ''}`}>
                    <span className='alpha-example-row__label'>Taille :</span>
                    <select
                        value={String(fontSize)}
                        onChange={event => {
                            const value = parseInt(event.target.value, 10);
                            onFontSizeChange(Number.isNaN(value) ? 32 : value);
                        }}
                        disabled={controlsDisabled}
                        className='alpha-input alpha-input--control alpha-input--grow'
                    >
                        <option value='16'>Petite</option>
                        <option value='24'>Moyenne</option>
                        <option value='32'>Grande</option>
                        <option value='48'>Très grande</option>
                    </select>
                </div>
            </div>
        </div>
    );
};
