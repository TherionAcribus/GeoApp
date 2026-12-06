/**
 * Persistance de l'état de vue du Plugins Browser.
 *
 * Les accès `StorageService` sont isolés ici et aucune fonction ne lève :
 * un stockage indisponible ou corrompu dégrade simplement en état par défaut.
 */

import { StorageService } from '@theia/core/lib/browser';

/** Clé `StorageService` unique pour l'état de vue du navigateur de plugins. */
export const PLUGINS_BROWSER_VIEW_STATE_STORAGE_KEY = 'geoapp.pluginsBrowser.viewState';

/** État visuel persisté du navigateur de plugins. */
export interface PluginsBrowserViewState {
    searchQuery?: string;
    sourceFilter?: string;
    categoryFilter?: string;
    enabledFilter?: string;
    filtersExpanded?: boolean;
    collapsedCategories?: string[];
}

/**
 * Valide défensivement ce qui sort du stockage : les champs d'un type
 * inattendu sont ignorés plutôt que de faire échouer la restauration.
 */
function normalizePluginsBrowserViewState(raw: unknown): PluginsBrowserViewState {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
        return {};
    }

    const candidate = raw as Record<string, unknown>;
    const state: PluginsBrowserViewState = {};

    if (typeof candidate.searchQuery === 'string') {
        state.searchQuery = candidate.searchQuery;
    }
    if (typeof candidate.sourceFilter === 'string') {
        state.sourceFilter = candidate.sourceFilter;
    }
    if (typeof candidate.categoryFilter === 'string') {
        state.categoryFilter = candidate.categoryFilter;
    }
    if (typeof candidate.enabledFilter === 'string') {
        state.enabledFilter = candidate.enabledFilter;
    }
    if (typeof candidate.filtersExpanded === 'boolean') {
        state.filtersExpanded = candidate.filtersExpanded;
    }
    if (Array.isArray(candidate.collapsedCategories)) {
        const categories = candidate.collapsedCategories.filter(
            (category): category is string => typeof category === 'string'
        );
        state.collapsedCategories = Array.from(new Set(categories));
    }

    return state;
}

/** Lit l'état enregistré (`{}` si absent ou illisible). */
export async function loadPluginsBrowserViewState(
    storageService: StorageService
): Promise<PluginsBrowserViewState> {
    try {
        const stored = await storageService.getData<unknown>(PLUGINS_BROWSER_VIEW_STATE_STORAGE_KEY);
        return normalizePluginsBrowserViewState(stored);
    } catch (error) {
        console.debug('[PluginsBrowser] lecture de l\'état de vue impossible:', error);
        return {};
    }
}

/** Écrit l'état complet de la vue (écrase l'entrée précédente). */
export async function savePluginsBrowserViewState(
    storageService: StorageService,
    state: PluginsBrowserViewState
): Promise<void> {
    try {
        await storageService.setData(PLUGINS_BROWSER_VIEW_STATE_STORAGE_KEY, state);
    } catch (error) {
        console.debug('[PluginsBrowser] écriture de l\'état de vue impossible:', error);
    }
}
