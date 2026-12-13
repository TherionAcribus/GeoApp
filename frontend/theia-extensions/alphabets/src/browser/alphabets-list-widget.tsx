/**
 * Widget de liste des alphabets (panel gauche).
 * Affiche la liste des alphabets disponibles avec recherche et filtres.
 */
import * as React from '@theia/core/shared/react';
import { injectable, postConstruct, inject } from '@theia/core/shared/inversify';
import { ReactWidget } from '@theia/core/lib/browser/widgets/react-widget';
import { MessageService, CommandService } from '@theia/core';
import { AlphabetsService } from './services/alphabets-service';
import { Alphabet, AlphabetsCommands } from '../common/alphabet-protocol';
import { EmptyState, LoadingState } from './state-views';
import { expandSearchTerms, normalizeSearchText, searchAlphabetsRanked } from './alphabet-search';
import { MAX_FONT_PREVIEW_LENGTH } from './components/list-alphabet-preview';
import {
    AlphabetListItem,
    alphabetHasLetters,
    alphabetHasNumbers,
    alphabetHasSpecialCharacters,
    computeAlphabetBadges
} from './components/list-alphabet-item';
import { ExampleControls, QuickFilters, SearchHeader } from './components/list-controls';
import {
    AlphabetCapabilityFilter,
    AlphabetExampleOption,
    AlphabetFamilyFilter,
    AlphabetFamilyFilterOption,
    AlphabetPreviewMode,
    AlphabetScopeFilter,
    AlphabetViewMode
} from './components/list-types';

const PRESET_EXAMPLE_OPTIONS: AlphabetExampleOption[] = [
    { label: 'ABC…', value: 'ABCDEFGHIJKLM' },
    { label: 'GEOCACHING', value: 'GEOCACHING' },
    { label: 'MYSTERY AI', value: 'MYSTERY AI' },
    { label: '12345 67890', value: '12345 67890' }
];

const CISTERCIAN_TOOL_ID = '__geoapp_cistercian_numerals_tool__';
const LIST_PREFERENCES_STORAGE_KEY = 'geoapp.alphabets.list.preferences';
const LIST_PREFERENCES_PREF = 'geoApp.alphabets.listPreferences';
const FAVORITE_ALPHABETS_PREF = 'geoApp.alphabets.favoriteIds';
const RECENT_ALPHABETS_PREF = 'geoApp.alphabets.recentIds';
const MAX_RECENT_ALPHABETS = 8;
const PERSIST_LIST_PREFERENCES_DELAY_MS = 800;

interface AlphabetListPreferencesPayload {
    showExamples?: boolean;
    exampleTextOption?: string;
    customExampleText?: string;
    fontSize?: number;
    scopeFilter?: AlphabetScopeFilter;
    familyFilter?: AlphabetFamilyFilter;
    capabilityFilter?: AlphabetCapabilityFilter;
    viewMode?: AlphabetViewMode;
    previewMode?: AlphabetPreviewMode;
    filtersExpanded?: boolean;
}

const FAMILY_FILTERS: AlphabetFamilyFilterOption[] = [
    { id: 'all', label: 'Toutes familles' },
    { id: 'fiction', label: 'Fiction' },
    { id: 'runes', label: 'Runes / ancien' },
    { id: 'communication', label: 'Signaux' },
    { id: 'numeric', label: 'Nombres' },
    { id: 'tactile', label: 'Tactile' },
    { id: 'visual', label: 'Graphiques' }
];

const CISTERCIAN_TOOL_ALPHABET: Alphabet = {
    id: CISTERCIAN_TOOL_ID,
    name: 'Chiffres cisterciens',
    description: 'Convertir une valeur en symbole, ou composer un symbole pour retrouver sa valeur.',
    type: 'numeral-tool',
    tags: ['numeral', 'cistercien', 'geocaching'],
    families: ['numeric'],
    alphabetConfig: {
        type: 'images',
        hasUpperCase: false,
        characters: {
            letters: [],
            numbers: [],
            special: {}
        }
    },
    source: 'official'
};

@injectable()
export class AlphabetsListWidget extends ReactWidget {

    static readonly ID = 'alphabets-list';
    static readonly LABEL = 'Alphabets';

    @inject(AlphabetsService)
    protected readonly alphabetsService!: AlphabetsService;

    @inject(MessageService)
    protected readonly messageService!: MessageService;

    @inject(CommandService)
    protected readonly commandService!: CommandService;

    // Liste complète conservée en mémoire : la recherche hors README est un
    // filtrage local instantané, elle ne doit jamais réécrire cette source.
    private allAlphabets: Alphabet[] = [];
    // Résultats du fallback serveur utilisé uniquement pour la recherche dans
    // les README. La clé associe ces résultats aux critères qui les ont produits
    // afin de ne jamais afficher une réponse réseau devenue obsolète.
    private serverSearchAlphabets: Alphabet[] | null = null;
    private serverSearchResultKey: string | null = null;
    private serverSearchLoading: boolean = false;
    private searchRequestSeq: number = 0;
    private loading: boolean = true;
    private searchQuery: string = '';
    private searchInName: boolean = true;
    private searchInTags: boolean = true;
    private searchInReadme: boolean = false;
    private debounceTimer: NodeJS.Timeout | null = null;
    private showExamples: boolean = false;
    private exampleTextOption: string = PRESET_EXAMPLE_OPTIONS[0].value;
    private customExampleText: string = '';
    private fontSize: number = 32;
    private scopeFilter: AlphabetScopeFilter = 'all';
    private familyFilter: AlphabetFamilyFilter = 'all';
    private capabilityFilter: AlphabetCapabilityFilter = 'all';
    private viewMode: AlphabetViewMode = 'detailed';
    private previewMode: AlphabetPreviewMode = 'hover';
    private filtersExpanded: boolean = false;
    private favoriteAlphabetIds: string[] = [];
    private recentAlphabetIds: string[] = [];
    private loadRequestSeq: number = 0;
    private persistListPreferencesTimer: NodeJS.Timeout | null = null;
    // Toute mutation faite avant la première réponse distante doit survivre à
    // cette réponse. Le diff avec le snapshot de départ est la seule source
    // fiable (pas d'horodatage par préférence) pour éviter de ressusciter un
    // favori supprimé ou d'écraser un réglage tout juste modifié.
    private localStateDirty: boolean = false;
    // Les badges dependent uniquement du contenu de l'alphabet : les memoiser
    // par objet garde la meme reference entre deux renders et preserve
    // l'efficacite du React.memo sur AlphabetListItem.
    private readonly badgeCache = new WeakMap<Alphabet, string[]>();

    @postConstruct()
    protected init(): void {
        this.id = AlphabetsListWidget.ID;
        this.title.label = AlphabetsListWidget.LABEL;
        this.title.caption = AlphabetsListWidget.LABEL;
        this.title.closable = true;
        this.title.iconClass = 'fa fa-language'; // Icône pour les alphabets
        
        this.loadListPreferences();
        void this.loadPersistentAlphabetState();
        this.update();
        this.loadAlphabets();
    }

    /**
     * Nettoie les timers encore actifs. La sauvegarde de préférences débouncée
     * est flushée plutôt qu'abandonnée : fermer le panneau ne doit pas perdre
     * le dernier réglage modifié par l'utilisateur.
     */
    dispose(): void {
        this.cancelPendingSearchTimer();
        if (this.persistListPreferencesTimer) {
            clearTimeout(this.persistListPreferencesTimer);
            this.persistListPreferencesTimer = null;
            void this.savePersistentListPreferences();
        }
        super.dispose();
    }

    /**
     * Charge la liste complète des alphabets depuis le backend.
     * Elle sert de source unique au filtrage local et n'est jamais remplacée
     * par un sous-ensemble de recherche.
     */
    private async loadAlphabets(): Promise<void> {
        const requestSeq = ++this.loadRequestSeq;
        try {
            this.loading = true;
            this.update();

            const alphabets = await this.alphabetsService.listAlphabets();
            if (requestSeq !== this.loadRequestSeq) {
                return;
            }
            this.allAlphabets = alphabets;
            this.loading = false;
            this.update();

            // Une recherche README active reste serveur-side : on la rejoue après
            // un chargement/refresh complet pour synchroniser les résultats.
            if (this.shouldUseServerSearch()) {
                await this.loadServerSearchResults();
            } else {
                this.clearServerSearchResults();
            }
        } catch (error) {
            if (requestSeq !== this.loadRequestSeq) {
                return;
            }
            console.error('Error loading alphabets:', error);
            this.messageService.error('Erreur lors du chargement des alphabets');
            this.loading = false;
            this.update();
        }
    }

    private hasActiveQuery(): boolean {
        return this.searchQuery.trim() !== '';
    }

    private shouldUseServerSearch(): boolean {
        return this.hasActiveQuery() && this.searchInReadme;
    }

    private hasAnySearchField(): boolean {
        return this.searchInName || this.searchInTags || this.searchInReadme;
    }

    private getServerSearchKey(): string | null {
        if (!this.shouldUseServerSearch()) {
            return null;
        }
        return JSON.stringify([
            this.searchQuery.trim(),
            this.searchInName,
            this.searchInTags,
            this.searchInReadme
        ]);
    }

    private clearServerSearchResults(): void {
        this.serverSearchAlphabets = null;
        this.serverSearchResultKey = null;
        this.serverSearchLoading = false;
    }

    private cancelPendingSearchTimer(): void {
        if (this.debounceTimer) {
            clearTimeout(this.debounceTimer);
            this.debounceTimer = null;
        }
    }

    /**
     * Déclenche la recherche. Hors README tout est recalculé localement au
     * rendu (donc sans debounce ni requête) ; seul le fallback README conserve
     * le debounce réseau historique.
     */
    private performSearch(): void {
        this.cancelPendingSearchTimer();
        // Invalide une éventuelle réponse réseau encore en vol : les critères
        // courants deviennent la seule version pertinente.
        this.searchRequestSeq++;

        if (!this.shouldUseServerSearch()) {
            this.clearServerSearchResults();
            return;
        }

        this.debounceTimer = setTimeout(() => {
            this.debounceTimer = null;
            void this.loadServerSearchResults();
        }, 500); // 500ms de debounce, uniquement pour la recherche README
    }

    /**
     * Recherche serveur réservée au contenu README, absent des métadonnées
     * chargées en mémoire côté client.
     */
    private async loadServerSearchResults(): Promise<void> {
        const searchKey = this.getServerSearchKey();
        if (!searchKey) {
            return;
        }
        const requestSeq = ++this.searchRequestSeq;
        this.serverSearchLoading = true;
        this.update();

        try {
            const alphabets = await this.alphabetsService.listAlphabets({
                query: this.searchQuery,
                search_in_name: this.searchInName,
                search_in_tags: this.searchInTags,
                search_in_readme: true
            });
            if (requestSeq !== this.searchRequestSeq || searchKey !== this.getServerSearchKey()) {
                return;
            }
            this.serverSearchAlphabets = alphabets;
            this.serverSearchResultKey = searchKey;
        } catch (error) {
            if (requestSeq !== this.searchRequestSeq) {
                return;
            }
            console.error('Error searching alphabets:', error);
            this.messageService.error('Erreur lors de la recherche dans les alphabets');
            this.clearServerSearchResults();
        } finally {
            if (requestSeq === this.searchRequestSeq) {
                this.serverSearchLoading = false;
                this.update();
            }
        }
    }

    private loadListPreferences(): void {
        try {
            const saved = localStorage.getItem(LIST_PREFERENCES_STORAGE_KEY);
            if (!saved) {
                return;
            }
            const preferences = JSON.parse(saved);
            this.showExamples = Boolean(preferences.showExamples);
            this.exampleTextOption = typeof preferences.exampleTextOption === 'string'
                ? preferences.exampleTextOption
                : this.exampleTextOption;
            this.customExampleText = typeof preferences.customExampleText === 'string'
                ? preferences.customExampleText
                : '';
            this.fontSize = typeof preferences.fontSize === 'number' ? preferences.fontSize : this.fontSize;
            this.scopeFilter = this.isScopeFilter(preferences.scopeFilter) ? preferences.scopeFilter : this.scopeFilter;
            this.familyFilter = this.isFamilyFilter(preferences.familyFilter)
                ? preferences.familyFilter
                : this.familyFilter;
            this.capabilityFilter = this.isCapabilityFilter(preferences.capabilityFilter)
                ? preferences.capabilityFilter
                : this.capabilityFilter;
            this.viewMode = preferences.viewMode === 'compact' || preferences.viewMode === 'detailed'
                ? preferences.viewMode
                : this.viewMode;
            this.previewMode = preferences.previewMode === 'always' || preferences.previewMode === 'hover'
                ? preferences.previewMode
                : this.previewMode;
            this.filtersExpanded = Boolean(preferences.filtersExpanded);
            this.favoriteAlphabetIds = this.normalizeStoredIds(preferences.favoriteAlphabetIds);
            this.recentAlphabetIds = this.normalizeStoredIds(preferences.recentAlphabetIds).slice(0, MAX_RECENT_ALPHABETS);
        } catch (error) {
            console.warn('AlphabetsListWidget: unable to load list preferences', error);
        }
    }

    private saveListPreferences(options: { scheduleBackendSave?: boolean; markLocalStateDirty?: boolean } = {}): void {
        const scheduleBackendSave = options.scheduleBackendSave !== false;
        const markLocalStateDirty = options.markLocalStateDirty !== false;
        try {
            localStorage.setItem(LIST_PREFERENCES_STORAGE_KEY, JSON.stringify({
                ...this.getListPreferencesPayload(),
                favoriteAlphabetIds: this.favoriteAlphabetIds,
                recentAlphabetIds: this.recentAlphabetIds
            }));
        } catch (error) {
            console.warn('AlphabetsListWidget: unable to save list preferences', error);
        }
        if (markLocalStateDirty) {
            this.localStateDirty = true;
        }
        // Les favoris/récents ont leur propre clé backend et un PATCH immédiat
        // dédié : leurs mutations passent scheduleBackendSave=false pour éviter
        // un second PATCH LIST_PREFERENCES qui n'aurait aucun changement utile.
        if (scheduleBackendSave) {
            this.schedulePersistentListPreferencesSave();
        }
    }

    private async loadPersistentAlphabetState(): Promise<void> {
        const initialFavorites = [...this.favoriteAlphabetIds];
        const initialRecents = [...this.recentAlphabetIds];
        const initialListPreferences = this.getListPreferencesPayload();

        // Un seul appel réseau pour les trois préférences (au lieu de trois).
        const allPreferences = await this.alphabetsService.getAllPreferences();
        const storedListPreferences = allPreferences[LIST_PREFERENCES_PREF];
        const storedFavorites = allPreferences[FAVORITE_ALPHABETS_PREF];
        const storedRecents = allPreferences[RECENT_ALPHABETS_PREF];
        const hasStoredListPreferences = this.isRecord(storedListPreferences)
            && Object.keys(storedListPreferences).length > 0;
        const localStateWasDirty = this.localStateDirty;
        const currentListPreferences = this.getListPreferencesPayload();

        // Choix de concurrence : les champs modifiés pendant le chargement
        // gagnent, mais les valeurs distantes non touchées sont tout de même
        // fusionnées. Les snapshots locaux permettent de distinguer une
        // suppression faite sous nos yeux d'un id simplement absent localement ;
        // sans cela, une union naive pourrait ressusciter un favori supprimé.
        if (hasStoredListPreferences) {
            this.applyListPreferences(storedListPreferences);
            if (localStateWasDirty) {
                const localOverrides: Record<string, unknown> = {};
                for (const key of Object.keys(currentListPreferences) as Array<keyof AlphabetListPreferencesPayload>) {
                    if (!Object.is(currentListPreferences[key], initialListPreferences[key])) {
                        localOverrides[key] = currentListPreferences[key];
                    }
                }
                this.applyListPreferences(localOverrides);
            }
        } else {
            void this.savePersistentListPreferences();
        }

        const remoteFavorites = this.normalizeStoredIds(storedFavorites);
        const remoteRecents = this.normalizeStoredIds(storedRecents).slice(0, MAX_RECENT_ALPHABETS);
        const shouldMigrateLocalState = remoteFavorites.length === 0 && remoteRecents.length === 0
            && (initialFavorites.length > 0 || initialRecents.length > 0);

        if (localStateWasDirty) {
            const removedFavorites = initialFavorites.filter(id => !this.favoriteAlphabetIds.includes(id));
            const removedRecents = initialRecents.filter(id => !this.recentAlphabetIds.includes(id));
            this.favoriteAlphabetIds = this.mergeStoredIdsPreferringLocal(
                this.favoriteAlphabetIds,
                remoteFavorites,
                removedFavorites
            );
            this.recentAlphabetIds = this.mergeStoredIdsPreferringLocal(
                this.recentAlphabetIds,
                remoteRecents,
                removedRecents
            ).slice(0, MAX_RECENT_ALPHABETS);
            this.saveListPreferences({ scheduleBackendSave: false, markLocalStateDirty: false });
            void this.savePersistentAlphabetState();
        } else if (shouldMigrateLocalState) {
            this.saveListPreferences({ scheduleBackendSave: false, markLocalStateDirty: false });
            void this.savePersistentAlphabetState();
        } else {
            this.favoriteAlphabetIds = remoteFavorites;
            this.recentAlphabetIds = remoteRecents;
            this.saveListPreferences({ scheduleBackendSave: false, markLocalStateDirty: false });
        }

        this.localStateDirty = false;
        this.update();
    }

    private savePersistentAlphabetState(): Promise<void> {
        return this.alphabetsService.updatePreferences({
            [FAVORITE_ALPHABETS_PREF]: this.favoriteAlphabetIds,
            [RECENT_ALPHABETS_PREF]: this.recentAlphabetIds
        }).catch(error => {
            console.warn('AlphabetsListWidget: unable to persist alphabet favorites/recent state', error);
        });
    }

    private getListPreferencesPayload(): AlphabetListPreferencesPayload {
        return {
            showExamples: this.showExamples,
            exampleTextOption: this.exampleTextOption,
            customExampleText: this.customExampleText,
            fontSize: this.fontSize,
            scopeFilter: this.scopeFilter,
            familyFilter: this.familyFilter,
            capabilityFilter: this.capabilityFilter,
            viewMode: this.viewMode,
            previewMode: this.previewMode,
            filtersExpanded: this.filtersExpanded
        };
    }

    private applyListPreferences(preferences: Record<string, unknown>): void {
        if ('showExamples' in preferences) {
            this.showExamples = Boolean(preferences.showExamples);
        }
        if (typeof preferences.exampleTextOption === 'string') {
            this.exampleTextOption = preferences.exampleTextOption;
        }
        if (typeof preferences.customExampleText === 'string') {
            this.customExampleText = preferences.customExampleText;
        }
        if (typeof preferences.fontSize === 'number') {
            this.fontSize = preferences.fontSize;
        }
        if (this.isScopeFilter(preferences.scopeFilter)) {
            this.scopeFilter = preferences.scopeFilter;
        }
        if (this.isFamilyFilter(preferences.familyFilter)) {
            this.familyFilter = preferences.familyFilter;
        }
        if (this.isCapabilityFilter(preferences.capabilityFilter)) {
            this.capabilityFilter = preferences.capabilityFilter;
        }
        if (preferences.viewMode === 'compact' || preferences.viewMode === 'detailed') {
            this.viewMode = preferences.viewMode;
        }
        if (preferences.previewMode === 'always' || preferences.previewMode === 'hover') {
            this.previewMode = preferences.previewMode;
        }
        if ('filtersExpanded' in preferences) {
            this.filtersExpanded = Boolean(preferences.filtersExpanded);
        }
    }

    private schedulePersistentListPreferencesSave(): void {
        if (this.persistListPreferencesTimer) {
            clearTimeout(this.persistListPreferencesTimer);
        }
        this.persistListPreferencesTimer = setTimeout(() => {
            this.persistListPreferencesTimer = null;
            void this.savePersistentListPreferences();
        }, PERSIST_LIST_PREFERENCES_DELAY_MS);
    }

    private savePersistentListPreferences(): Promise<void> {
        return this.alphabetsService.updatePreferences({
            [LIST_PREFERENCES_PREF]: this.getListPreferencesPayload()
        }).catch(error => {
            console.warn('AlphabetsListWidget: unable to persist list preferences', error);
        });
    }

    private isFamilyFilter(value: unknown): value is AlphabetFamilyFilter {
        return FAMILY_FILTERS.some(filter => filter.id === value);
    }

    private isScopeFilter(value: unknown): value is AlphabetScopeFilter {
        return value === 'all' || value === 'favorites' || value === 'recent';
    }

    private isCapabilityFilter(value: unknown): value is AlphabetCapabilityFilter {
        return value === 'all' || value === 'letters' || value === 'numbers' || value === 'special';
    }

    private normalizeStoredIds(value: unknown): string[] {
        return Array.isArray(value)
            ? value.filter((item): item is string => typeof item === 'string' && item.trim().length > 0)
            : [];
    }

    private mergeStoredIdsPreferringLocal(localIds: string[], remoteIds: string[], locallyRemovedIds: string[]): string[] {
        const removed = new Set(locallyRemovedIds);
        const seen = new Set<string>();
        const merged: string[] = [];
        const append = (id: string): void => {
            if (!seen.has(id)) {
                seen.add(id);
                merged.push(id);
            }
        };

        // L'ordre local garde la priorité (notamment pour les récents), puis on
        // complète avec les ids distants que l'utilisateur n'a pas supprimés
        // pendant la fenêtre de chargement.
        localIds.forEach(append);
        remoteIds.filter(id => !removed.has(id)).forEach(append);
        return merged;
    }

    private isRecord(value: unknown): value is Record<string, unknown> {
        return typeof value === 'object' && value !== null && !Array.isArray(value);
    }

    /**
     * Retourne le texte à afficher pour les exemples.
     */
    private getPreviewText(): string {
        if (!this.showExamples) {
            return '';
        }

        if (this.exampleTextOption === 'custom') {
            return (this.customExampleText || '').substring(0, MAX_FONT_PREVIEW_LENGTH);
        }

        return this.exampleTextOption.substring(0, MAX_FONT_PREVIEW_LENGTH);
    }

    /**
     * Actualise la liste des alphabets.
     */
    public async refresh(): Promise<void> {
        this.cancelPendingSearchTimer();
        this.searchRequestSeq++;
        this.alphabetsService.invalidateCache();
        await this.loadAlphabets();
        this.messageService.info('Liste des alphabets actualisée');
    }

    /**
     * Force la redécouverte des alphabets.
     */
    public async discover(): Promise<void> {
        this.cancelPendingSearchTimer();
        // Invalide un chargement/recherche encore en vol : le résultat de
        // discover devient la nouvelle source complète de vérité, sauf si un
        // chargement plus récent a lui-même pris le relais entre-temps.
        const requestSeq = ++this.loadRequestSeq;
        this.searchRequestSeq++;
        try {
            const result = await this.alphabetsService.discoverAlphabets();
            if (requestSeq !== this.loadRequestSeq) {
                return;
            }
            this.allAlphabets = result.alphabets;
            // discover invalide volontairement un chargement en vol : il doit
            // donc aussi reprendre l'état loading pour ne pas laisser le spinner
            // actif si cette ancienne requête se termine ensuite en résultat stale.
            this.loading = false;
            if (this.shouldUseServerSearch()) {
                await this.loadServerSearchResults();
            } else {
                this.clearServerSearchResults();
            }
            this.update();
            this.messageService.info(`${result.count} alphabet(s) découvert(s)`);
        } catch (error) {
            if (requestSeq === this.loadRequestSeq) {
                this.loading = false;
                this.update();
            }
            console.error('Error discovering alphabets:', error);
            this.messageService.error('Erreur lors de la découverte des alphabets');
        }
    }

    /**
     * Rendu du widget.
     */
    protected render(): React.ReactNode {
        // Filtre + tri calcules une seule fois par rendu, partages entre le
        // compteur de l'en-tete et la liste.
        const displayedAlphabets = this.getDisplayedAlphabets();
        const displayedAlphabetCount = displayedAlphabets.filter(alphabet => alphabet.id !== CISTERCIAN_TOOL_ID).length;
        const includesCistercianTool = displayedAlphabets.some(alphabet => alphabet.id === CISTERCIAN_TOOL_ID);
        const quickFilters = this.filtersExpanded ? (
            <QuickFilters
                scopeFilter={this.scopeFilter}
                familyFilter={this.familyFilter}
                capabilityFilter={this.capabilityFilter}
                viewMode={this.viewMode}
                previewMode={this.previewMode}
                showExamples={this.showExamples}
                favoriteCount={this.countExistingAlphabetIds(this.favoriteAlphabetIds)}
                recentCount={this.countExistingAlphabetIds(this.recentAlphabetIds)}
                familyFilters={FAMILY_FILTERS}
                onScopeFilterChange={this.handleScopeFilterChange}
                onFamilyFilterChange={this.handleFamilyFilterChange}
                onCapabilityFilterChange={this.handleCapabilityFilterChange}
                onViewModeChange={this.handleViewModeChange}
                onPreviewModeChange={this.handlePreviewModeChange}
            />
        ) : undefined;

        return (
            <div className='alphabets-list-container'>
                <SearchHeader
                    searchQuery={this.searchQuery}
                    searchBusy={this.loading || this.serverSearchLoading}
                    displayedCount={displayedAlphabetCount}
                    includesCistercianTool={includesCistercianTool}
                    filtersExpanded={this.filtersExpanded}
                    activeFilterCount={this.countActiveFilters()}
                    searchInName={this.searchInName}
                    searchInTags={this.searchInTags}
                    searchInReadme={this.searchInReadme}
                    quickFilters={quickFilters}
                    onSearchQueryChange={this.handleSearchQueryChange}
                    onSearchEnter={this.handleSearchEnter}
                    onClearSearch={this.handleClearSearch}
                    onRefresh={this.handleRefresh}
                    onToggleFilters={this.handleToggleFilters}
                    onSearchInNameChange={this.handleSearchInNameChange}
                    onSearchInTagsChange={this.handleSearchInTagsChange}
                    onSearchInReadmeChange={this.handleSearchInReadmeChange}
                />
                {this.filtersExpanded && (
                    <ExampleControls
                        showExamples={this.showExamples}
                        exampleTextOption={this.exampleTextOption}
                        customExampleText={this.customExampleText}
                        fontSize={this.fontSize}
                        presetOptions={PRESET_EXAMPLE_OPTIONS}
                        onShowExamplesChange={this.handleShowExamplesChange}
                        onExampleTextOptionChange={this.handleExampleTextOptionChange}
                        onCustomExampleTextChange={this.handleCustomExampleTextChange}
                        onFontSizeChange={this.handleFontSizeChange}
                    />
                )}
                {this.renderContent(displayedAlphabets)}
            </div>
        );
    }

    /**
     * Nombre de filtres actifs (hors defaut) : signal visible meme replie.
     */
    private countActiveFilters(): number {
        let count = 0;
        if (this.scopeFilter !== 'all') {
            count++;
        }
        if (this.familyFilter !== 'all') {
            count++;
        }
        if (this.capabilityFilter !== 'all') {
            count++;
        }
        return count;
    }

    private isFavorite(alphabetId: string): boolean {
        return this.favoriteAlphabetIds.includes(alphabetId);
    }

    private countExistingAlphabetIds(ids: string[]): number {
        // Les listes persistées peuvent contenir des ids supprimés du disque.
        // L'outil cistercien est injecté côté client mais bien présent dans la
        // liste : il compte donc comme un item valide, sans être un alphabet.
        const existingIds = new Set([
            ...this.allAlphabets.map(alphabet => alphabet.id),
            CISTERCIAN_TOOL_ID
        ]);
        return new Set(ids.filter(id => existingIds.has(id))).size;
    }

    private toggleFavorite(alphabetId: string): void {
        if (this.isFavorite(alphabetId)) {
            this.favoriteAlphabetIds = this.favoriteAlphabetIds.filter(id => id !== alphabetId);
        } else {
            this.favoriteAlphabetIds = [alphabetId, ...this.favoriteAlphabetIds];
        }
        this.saveListPreferences({ scheduleBackendSave: false });
        void this.savePersistentAlphabetState();
        this.update();
    }

    /** Pré-remplit la recherche depuis une sélection externe (ex. barre d'actions de description). */
    public searchSelection(value: string): void {
        this.handleSearchQueryChange(value);
    }

    private readonly handleSearchQueryChange = (value: string): void => {
        this.searchQuery = value;
        this.update();
        this.performSearch();
    };

    private readonly handleSearchEnter = (): void => {
        // En recherche locale le rendu est déjà à jour ; Enter ne force que le
        // fallback réseau README, sans recharger la liste.
        this.cancelPendingSearchTimer();
        if (this.shouldUseServerSearch()) {
            void this.loadServerSearchResults();
        }
    };

    private readonly handleClearSearch = (): void => {
        // Annule aussi le debounce README en attente : sinon il repartirait
        // avec l'ancienne requête après l'effacement.
        this.cancelPendingSearchTimer();
        this.searchRequestSeq++;
        this.searchQuery = '';
        this.clearServerSearchResults();
        this.update();
    };

    private readonly handleRefresh = (): void => {
        void this.refresh();
    };

    private readonly handleToggleFilters = (): void => {
        this.filtersExpanded = !this.filtersExpanded;
        this.saveListPreferences();
        this.update();
    };

    private readonly handleSearchInNameChange = (checked: boolean): void => {
        this.searchInName = checked;
        this.update();
        if (this.searchQuery) {
            this.performSearch();
        }
    };

    private readonly handleSearchInTagsChange = (checked: boolean): void => {
        this.searchInTags = checked;
        this.update();
        if (this.searchQuery) {
            this.performSearch();
        }
    };

    private readonly handleSearchInReadmeChange = (checked: boolean): void => {
        this.searchInReadme = checked;
        this.update();
        if (this.searchQuery) {
            this.performSearch();
        }
    };

    private readonly handleScopeFilterChange = (value: AlphabetScopeFilter): void => {
        this.scopeFilter = value;
        this.saveListPreferences();
        this.update();
    };

    private readonly handleFamilyFilterChange = (value: AlphabetFamilyFilter): void => {
        this.familyFilter = value;
        this.saveListPreferences();
        this.update();
    };

    private readonly handleCapabilityFilterChange = (value: AlphabetCapabilityFilter): void => {
        this.capabilityFilter = value;
        this.saveListPreferences();
        this.update();
    };

    private readonly handleViewModeChange = (value: AlphabetViewMode): void => {
        this.viewMode = value;
        this.saveListPreferences();
        this.update();
    };

    private readonly handlePreviewModeChange = (value: AlphabetPreviewMode): void => {
        this.previewMode = value;
        this.saveListPreferences();
        this.update();
    };

    private readonly handleShowExamplesChange = (show: boolean): void => {
        this.showExamples = show;
        this.saveListPreferences();
        this.update();
    };

    private readonly handleExampleTextOptionChange = (value: string): void => {
        this.exampleTextOption = value;
        this.saveListPreferences();
        this.update();
    };

    private readonly handleCustomExampleTextChange = (value: string): void => {
        this.customExampleText = value;
        this.saveListPreferences();
        this.update();
    };

    private readonly handleFontSizeChange = (value: number): void => {
        this.fontSize = value;
        this.saveListPreferences();
        this.update();
    };

    /**
     * Rendu du contenu (liste des alphabets ou loading).
     */
    private renderContent(displayedAlphabets: Alphabet[]): React.ReactNode {
        // Spinner plein ecran uniquement pour le tout premier chargement (rien a
        // montrer encore). Pour une recherche/actualisation ulterieure, on garde
        // la liste precedente affichee (allAlphabets n'est ecrase qu'a la
        // reponse) et on signale le chargement en cours via l'icone actualiser
        // (voir SearchHeader) plutot que de vider tout le panneau.
        if (this.loading && this.allAlphabets.length === 0) {
            return <LoadingState />;
        }

        if (this.hasActiveQuery() && !this.hasAnySearchField()) {
            return (
                <EmptyState
                    icon='fa-search'
                    title='Activez au moins un champ de recherche'
                    description='Cochez Nom & Description, Tags ou Description longue (README) pour lancer la recherche.'
                />
            );
        }

        if (displayedAlphabets.length === 0) {
            return (
                <EmptyState
                    icon='fa-font'
                    title={this.hasActiveQuery() ? 'Aucun alphabet trouvé pour cette recherche' : 'Aucun alphabet disponible'}
                />
            );
        }

        const previewText = this.getPreviewText();
        const shouldRenderPreview = this.showExamples && previewText.length > 0;

        return (
            <div role='list'>
                {displayedAlphabets.map(alphabet =>
                    this.renderAlphabetItem(alphabet, shouldRenderPreview ? previewText : '')
                )}
            </div>
        );
    }

    /**
     * Rendu d'un item d'alphabet.
     */
    private getAlphabetBadges(alphabet: Alphabet, isCistercianTool: boolean): string[] {
        const cached = this.badgeCache.get(alphabet);
        if (cached) {
            return cached;
        }
        const badges = computeAlphabetBadges(alphabet, isCistercianTool);
        this.badgeCache.set(alphabet, badges);
        return badges;
    }

    private renderAlphabetItem(alphabet: Alphabet, previewText: string): React.ReactNode {
        const isCistercianTool = alphabet.id === CISTERCIAN_TOOL_ID;
        return (
            <AlphabetListItem
                key={alphabet.id}
                alphabet={alphabet}
                isCistercianTool={isCistercianTool}
                isCompact={this.viewMode === 'compact'}
                isFavorite={this.isFavorite(alphabet.id)}
                badges={this.getAlphabetBadges(alphabet, isCistercianTool)}
                previewText={previewText}
                previewMode={this.previewMode}
                fontSize={this.fontSize}
                searchQuery={this.searchQuery}
                alphabetsService={this.alphabetsService}
                onOpen={this.handleOpenAlphabet}
                onToggleFavorite={this.handleToggleFavorite}
            />
        );
    }

    private readonly handleOpenAlphabet = (alphabet: Alphabet): void => {
        this.openAlphabet(alphabet);
    };

    private readonly handleToggleFavorite = (alphabetId: string): void => {
        this.toggleFavorite(alphabetId);
    };

    /**
     * Ouvre un alphabet en exécutant la commande OPEN_VIEWER.
     */
    private openAlphabet(alphabet: Alphabet): void {
        if (alphabet.id === CISTERCIAN_TOOL_ID) {
            this.markRecentAlphabet(alphabet.id);
            this.openCistercianTool();
            return;
        }

        try {
            this.markRecentAlphabet(alphabet.id);
            this.commandService.executeCommand(AlphabetsCommands.OPEN_VIEWER.id, alphabet.id)
                .catch(err => console.error('AlphabetsListWidget: Error executing command:', err));
        } catch (error) {
            console.error('AlphabetsListWidget: Error calling executeCommand:', error);
        }
    }

    private markRecentAlphabet(alphabetId: string): void {
        this.recentAlphabetIds = [
            alphabetId,
            ...this.recentAlphabetIds.filter(id => id !== alphabetId)
        ].slice(0, MAX_RECENT_ALPHABETS);
        this.saveListPreferences({ scheduleBackendSave: false });
        void this.savePersistentAlphabetState();
        this.update();
    }

    private openCistercianTool(): void {
        try {
            this.commandService.executeCommand(AlphabetsCommands.OPEN_CISTERCIAN.id)
                .catch(err => console.error('AlphabetsListWidget: Error opening cistercian tool:', err));
        } catch (error) {
            console.error('AlphabetsListWidget: Error calling cistercian command:', error);
        }
    }

    private getRankedSearchAlphabets(query: string): Alphabet[] {
        const serverSearchKey = this.getServerSearchKey();
        if (serverSearchKey && this.serverSearchResultKey === serverSearchKey && this.serverSearchAlphabets) {
            return this.serverSearchAlphabets;
        }

        // Tant que le fallback README n'a pas répondu (ou quand il est désactivé),
        // les métadonnées complètes déjà en mémoire suffisent au ranking local.
        return searchAlphabetsRanked(query, this.allAlphabets, {
            searchInName: this.searchInName,
            searchInTags: this.searchInTags,
            searchInReadme: false
        });
    }

    private getDisplayedAlphabets(): Alphabet[] {
        const query = this.searchQuery.trim();
        if (query) {
            const cistercianMatches = this.matchesLocalSearch(CISTERCIAN_TOOL_ALPHABET, query)
                ? [CISTERCIAN_TOOL_ALPHABET]
                : [];
            return [...this.getRankedSearchAlphabets(query), ...cistercianMatches]
                .filter(alphabet => this.matchesActiveFilters(alphabet));
        }

        return [...this.allAlphabets, CISTERCIAN_TOOL_ALPHABET]
            .filter(alphabet => this.matchesActiveFilters(alphabet))
            .sort((a, b) => this.compareDisplayedAlphabets(a, b));
    }

    private matchesActiveFilters(alphabet: Alphabet): boolean {
        if (this.scopeFilter === 'favorites' && !this.isFavorite(alphabet.id)) {
            return false;
        }
        if (this.scopeFilter === 'recent' && !this.recentAlphabetIds.includes(alphabet.id)) {
            return false;
        }

        if (!this.matchesFamilyFilter(alphabet)) {
            return false;
        }

        if (this.capabilityFilter === 'letters' && !alphabetHasLetters(alphabet)) {
            return false;
        }
        if (this.capabilityFilter === 'numbers' && !alphabetHasNumbers(alphabet)) {
            return false;
        }
        if (this.capabilityFilter === 'special' && !alphabetHasSpecialCharacters(alphabet)) {
            return false;
        }

        return true;
    }

    private compareDisplayedAlphabets(a: Alphabet, b: Alphabet): number {
        if (this.scopeFilter === 'recent') {
            const aIndex = this.recentAlphabetIds.indexOf(a.id);
            const bIndex = this.recentAlphabetIds.indexOf(b.id);
            if (aIndex !== bIndex) {
                return aIndex - bIndex;
            }
        }

        if (this.scopeFilter === 'favorites') {
            const aIndex = this.favoriteAlphabetIds.indexOf(a.id);
            const bIndex = this.favoriteAlphabetIds.indexOf(b.id);
            if (aIndex !== bIndex) {
                return aIndex - bIndex;
            }
        }

        return a.name.localeCompare(b.name, 'fr', { sensitivity: 'base' });
    }

    private matchesFamilyFilter(alphabet: Alphabet): boolean {
        return this.familyFilter === 'all'
            || (Array.isArray(alphabet.families) && alphabet.families.includes(this.familyFilter));
    }

    private matchesLocalSearch(alphabet: Alphabet, query: string): boolean {
        const terms = expandSearchTerms(query).filter(term => term.length > 0);
        if (terms.length === 0) {
            return false;
        }

        const haystacks: string[] = [];
        if (this.searchInName) {
            haystacks.push(alphabet.name, alphabet.description);
        }
        if (this.searchInTags && alphabet.tags) {
            haystacks.push(...alphabet.tags);
        }
        if (alphabet.search_matches?.length) {
            haystacks.push(...alphabet.search_matches);
        }

        return haystacks.some(value => {
            const normalizedHaystack = normalizeSearchText(value);
            return terms.some(term => normalizedHaystack.includes(term));
        });
    }
}

