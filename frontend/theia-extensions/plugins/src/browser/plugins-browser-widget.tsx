/**
 * Widget Plugins Browser - Liste et gestion des plugins.
 * 
 * Ce widget affiche la liste des plugins disponibles avec des filtres,
 * permet de voir les détails et de rafraîchir la liste.
 */

import * as React from '@theia/core/shared/react';
import { injectable, inject, postConstruct } from '@theia/core/shared/inversify';
import { ReactWidget } from '@theia/core/lib/browser/widgets/react-widget';
import { ConfirmDialog, Dialog, SingleTextInputDialog, StorageService } from '@theia/core/lib/browser';
import { MessageService } from '@theia/core/lib/common/message-service';
import { PluginsService } from '../common/plugin-protocol';
import { Plugin, PluginFilters, PluginsStatus } from '../common/plugin-protocol';
import { PluginExecutorContribution } from './plugins-contribution';
import {
    loadPluginsBrowserViewState,
    PluginsBrowserViewState,
    savePluginsBrowserViewState,
} from './plugins-browser-view-state';

type PluginSourceFilter = 'all' | 'official' | 'custom';
type PluginEnabledFilter = 'all' | 'enabled' | 'disabled';

/**
 * Widget pour naviguer dans les plugins disponibles.
 */
@injectable()
export class PluginsBrowserWidget extends ReactWidget {
    
    static readonly ID = 'mysterai-plugins-browser';
    static readonly LABEL = 'Plugin List';
    
    @inject(PluginsService)
    protected readonly pluginsService!: PluginsService;
    
    @inject(MessageService)
    protected readonly messageService!: MessageService;

    @inject(StorageService)
    protected readonly storageService!: StorageService;
    
    @inject(PluginExecutorContribution)
    protected readonly pluginExecutorContribution!: PluginExecutorContribution;
    
    // État du widget
    protected plugins: Plugin[] = [];
    protected filteredPlugins: Plugin[] = [];
    protected loading = true;
    protected error: string | undefined;
    protected status: PluginsStatus | undefined;

    // Plugins en cours d'action (toggle / reload) : leurs contrôles sont gelés
    protected busyPlugins = new Set<string>();

    // Catégories repliées dans la vue groupée (par défaut tout est déplié)
    protected collapsedCategories = new Set<string>();

    // Champ fichier caché pour l'installation d'archives .zip
    protected fileInputRef = React.createRef<HTMLInputElement>();
    
    // Filtres
    protected sourceFilter: PluginSourceFilter = 'all';
    protected categoryFilter = 'all';
    protected enabledFilter: PluginEnabledFilter = 'all';
    protected searchQuery = '';

    // Panneau des filtres avancés (source / catégorie / statut) replié par défaut
    protected filtersExpanded = false;

    // Catégories disponibles, avec le nombre de plugins par catégorie
    protected availableCategories: string[] = [];
    protected categoryCounts = new Map<string, number>();
    
    constructor() {
        super();
        this.id = PluginsBrowserWidget.ID;
        this.title.label = PluginsBrowserWidget.LABEL;
        this.title.caption = PluginsBrowserWidget.LABEL;
        this.title.closable = true;
        this.title.iconClass = 'fa fa-puzzle-piece';
    }
    
    @postConstruct()
    protected async init(): Promise<void> {
        // Restaurer les filtres avant le premier chargement : fetchPlugins
        // applique ensuite directement l'état choisi par l'utilisateur.
        const viewState = await loadPluginsBrowserViewState(this.storageService);
        this.restoreViewState(viewState);
        this.update();
        void this.loadPlugins();
    }

    /**
     * Restaure l'état persisté en ignorant les valeurs hors domaine.
     */
    protected restoreViewState(state: PluginsBrowserViewState): void {
        if (state.searchQuery !== undefined) {
            this.searchQuery = state.searchQuery;
        }
        if (state.sourceFilter === 'all' || state.sourceFilter === 'official' || state.sourceFilter === 'custom') {
            this.sourceFilter = state.sourceFilter;
        }
        if (state.categoryFilter !== undefined) {
            this.categoryFilter = state.categoryFilter;
        }
        if (state.enabledFilter === 'all' || state.enabledFilter === 'enabled' || state.enabledFilter === 'disabled') {
            this.enabledFilter = state.enabledFilter;
        }
        if (state.filtersExpanded !== undefined) {
            this.filtersExpanded = state.filtersExpanded;
        }
        if (state.collapsedCategories !== undefined) {
            this.collapsedCategories.clear();
            state.collapsedCategories.forEach(category => this.collapsedCategories.add(category));
        }
        this.applyFilters();
    }

    /**
     * Persiste l'état courant de la vue sans bloquer l'interaction.
     */
    protected persistViewState(): void {
        void savePluginsBrowserViewState(this.storageService, {
            searchQuery: this.searchQuery,
            sourceFilter: this.sourceFilter,
            categoryFilter: this.categoryFilter,
            enabledFilter: this.enabledFilter,
            filtersExpanded: this.filtersExpanded,
            collapsedCategories: Array.from(this.collapsedCategories),
        });
    }
    
    /**
     * Charge la liste des plugins depuis le backend.
     */
    async loadPlugins(): Promise<void> {
        this.loading = true;
        this.error = undefined;
        this.update();
        
        try {
            await this.fetchPlugins();
            this.loading = false;
            this.update();

        } catch (err) {
            this.error = err instanceof Error ? err.message : 'Erreur inconnue';
            this.loading = false;
            this.update();
            this.messageService.error(`Erreur lors du chargement des plugins: ${this.error}`);
        }
    }

    /**
     * Récupère la liste des plugins et leur statut sans toucher au spinner :
     * utilisé par loadPlugins et pour le rafraîchissement silencieux après
     * une action sur un plugin.
     */
    protected async fetchPlugins(): Promise<void> {
        // enabled=false côté backend signifie « ne pas restreindre aux
        // plugins activés » : la liste complète est nécessaire au filtre
        // « Désactivés » (appliqué localement).
        const [plugins, status] = await Promise.all([
            this.pluginsService.listPlugins({ enabled: false }),
            this.pluginsService.getPluginsStatus().catch(err => {
                console.warn('Statut des plugins indisponible:', err);
                return undefined;
            })
        ]);
        this.plugins = plugins;
        this.status = status;
        this.extractCategories();
        this.applyFilters();
    }
    
    /**
     * Extrait les catégories uniques des plugins.
     */
    protected extractCategories(): void {
        const categoriesSet = new Set<string>();
        this.categoryCounts.clear();

        this.plugins.forEach(plugin => {
            if (plugin.categories) {
                // Set par plugin : une catégorie dupliquée dans le manifeste
                // ne doit compter qu'une fois (sémantique du filtre : le
                // plugin matche si l'une de ses catégories matche).
                new Set(plugin.categories).forEach(cat => {
                    categoriesSet.add(cat);
                    this.categoryCounts.set(cat, (this.categoryCounts.get(cat) ?? 0) + 1);
                });
            }
        });

        this.availableCategories = Array.from(categoriesSet).sort();

        // La catégorie sélectionnée peut avoir disparu (suppression ou
        // renommage du dernier plugin qui la portait) : le filtre redevient
        // « Toutes » pour éviter une liste vide sans cause visible.
        if (this.categoryFilter !== 'all' && !this.availableCategories.includes(this.categoryFilter)) {
            this.categoryFilter = 'all';
        }
    }
    
    /**
     * Applique les filtres sur la liste des plugins.
     */
    protected applyFilters(): void {
        let filtered = [...this.plugins];
        
        // Filtre par source
        if (this.sourceFilter !== 'all') {
            filtered = filtered.filter(p => p.source === this.sourceFilter);
        }
        
        // Filtre par catégorie
        if (this.categoryFilter !== 'all') {
            filtered = filtered.filter(p =>
                p.categories?.includes(this.categoryFilter)
            );
        }
        
        // Filtre par statut enabled
        if (this.enabledFilter === 'enabled') {
            filtered = filtered.filter(p => p.enabled === true);
        } else if (this.enabledFilter === 'disabled') {
            filtered = filtered.filter(p => p.enabled === false);
        }
        
        // Filtre par recherche textuelle (insensible aux accents, étendu
        // aux catégories du plugin)
        if (this.searchQuery.trim()) {
            const query = this.normalizeSearchText(this.searchQuery);
            filtered = filtered.filter(p =>
                this.normalizeSearchText(p.name).includes(query) ||
                (p.description !== undefined && this.normalizeSearchText(p.description).includes(query)) ||
                (p.author !== undefined && this.normalizeSearchText(p.author).includes(query)) ||
                (p.categories !== undefined && p.categories.some(cat => this.normalizeSearchText(cat).includes(query)))
            );
        }

        this.filteredPlugins = filtered;
    }

    /**
     * Normalise un texte pour la recherche : minuscules sans accents,
     * pour que « decodage » trouve « décodage ».
     */
    protected normalizeSearchText(text: string): string {
        return text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
    }
    
    /**
     * Rafraîchit la liste des plugins.
     *
     * Si la liste est déjà chargée, le rafraîchissement est silencieux :
     * pas de spinner, la liste reste affichée pendant le rechargement et
     * la position de défilement est préservée. En cas d'erreur, la liste
     * existante reste affichée et l'échec est signalé par un toast.
     */
    async refresh(): Promise<void> {
        if (this.plugins.length > 0) {
            try {
                await this.fetchPlugins();
                // Les données sont fraîches : une erreur d'un chargement
                // précédent ne doit plus masquer la liste.
                this.error = undefined;
                this.update();
                this.messageService.info('Liste des plugins rafraîchie');
            } catch (err) {
                const message = err instanceof Error ? err.message : 'Erreur inconnue';
                this.messageService.error(`Erreur lors du rafraîchissement des plugins: ${message}`);
            }
            return;
        }

        // Premier chargement (ou liste vide) : comportement avec spinner.
        await this.loadPlugins();
        // loadPlugins absorbe les erreurs (elles sont affichées dans le widget
        // et notifiées) : le message de succès ne doit pas masquer un échec.
        if (!this.error) {
            this.messageService.info('Liste des plugins rafraîchie');
        }
    }
    
    /**
     * Demande au backend de redécouvrir les plugins.
     */
    async discoverPlugins(): Promise<void> {
        try {
            // POST /api/plugins/discover est synchrone : la liste peut être
            // rechargée immédiatement.
            const result = await this.pluginsService.discoverPlugins();
            await this.loadPlugins();

            const errorCount = Object.keys(result.errors).length;
            if (errorCount > 0) {
                this.messageService.warn(
                    `${result.discovered} plugin(s) découvert(s), ${errorCount} erreur(s) — détail dans la liste des plugins`
                );
            } else {
                this.messageService.info(`${result.discovered} plugin(s) découvert(s)`);
            }

        } catch (err) {
            const message = err instanceof Error ? err.message : 'Erreur inconnue';
            this.messageService.error(`Erreur lors de la redécouverte: ${message}`);
        }
    }
    
    /**
     * Gère le changement de filtre de source.
     */
    protected handleSourceFilterChange = (event: React.ChangeEvent<HTMLSelectElement>): void => {
        this.sourceFilter = event.target.value as PluginSourceFilter;
        this.applyFilters();
        this.update();
        this.persistViewState();
    };
    
    /**
     * Gère le changement de filtre de catégorie.
     */
    protected handleCategoryFilterChange = (event: React.ChangeEvent<HTMLSelectElement>): void => {
        this.categoryFilter = event.target.value;
        this.applyFilters();
        this.update();
        this.persistViewState();
    };
    
    /**
     * Gère le changement de filtre enabled.
     */
    protected handleEnabledFilterChange = (event: React.ChangeEvent<HTMLSelectElement>): void => {
        this.enabledFilter = event.target.value as PluginEnabledFilter;
        this.applyFilters();
        this.update();
        this.persistViewState();
    };
    
    /**
     * Gère le changement de recherche.
     */
    protected handleSearchChange = (event: React.ChangeEvent<HTMLInputElement>): void => {
        this.searchQuery = event.target.value;
        this.applyFilters();
        this.update();
        this.persistViewState();
    };

    /**
     * Replie ou déplie le panneau des filtres avancés.
     */
    protected handleToggleFilters = (): void => {
        this.filtersExpanded = !this.filtersExpanded;
        this.update();
        this.persistViewState();
    };

    /**
     * Indique si la recherche ou l'un des filtres est actif (non défaut).
     */
    protected hasActiveFilters(): boolean {
        return this.searchQuery.trim() !== ''
            || this.sourceFilter !== 'all'
            || this.categoryFilter !== 'all'
            || this.enabledFilter !== 'all';
    }

    /**
     * Indique si l'un des filtres avancés (selects) est actif : le bouton
     * de bascule est alors mis en évidence même quand le panneau est replié.
     */
    protected hasActiveSelectFilter(): boolean {
        return this.sourceFilter !== 'all'
            || this.categoryFilter !== 'all'
            || this.enabledFilter !== 'all';
    }

    /**
     * Remet la recherche et tous les filtres à leurs valeurs par défaut.
     */
    protected handleResetFilters = (): void => {
        this.searchQuery = '';
        this.sourceFilter = 'all';
        this.categoryFilter = 'all';
        this.enabledFilter = 'all';
        this.applyFilters();
        this.update();
        this.persistViewState();
    };

    /**
     * Gère le clic sur un plugin - Ouvre le Plugin Executor avec le plugin pré-sélectionné.
     */
    protected handlePluginClick = (plugin: Plugin): void => {
        if (plugin.enabled !== true) {
            this.messageService.info(
                `Le plugin ${plugin.name} est désactivé. Activez-le pour l'utiliser.`
            );
            return;
        }
        this.pluginExecutorContribution.openWithPlugin(plugin.name);
    };

    /**
     * Active ou désactive un plugin, puis rafraîchit la liste et les outils.
     */
    protected async togglePluginEnabled(plugin: Plugin): Promise<void> {
        this.busyPlugins.add(plugin.name);
        this.update();

        try {
            await this.pluginsService.setPluginEnabled(plugin.name, !plugin.enabled);
            await this.fetchPlugins();
            this.messageService.info(
                `Plugin ${plugin.name} ${plugin.enabled ? 'désactivé' : 'activé'}`
            );
        } catch (err) {
            const message = err instanceof Error ? err.message : 'Erreur inconnue';
            this.messageService.error(
                `Erreur lors du changement d'état du plugin: ${message}`
            );
        } finally {
            this.busyPlugins.delete(plugin.name);
            this.update();
        }
    }

    /**
     * Recharge un plugin (code rechargé depuis le disque).
     */
    protected async reloadPlugin(plugin: Plugin): Promise<void> {
        this.busyPlugins.add(plugin.name);
        this.update();

        try {
            await this.pluginsService.reloadPlugin(plugin.name);
            this.messageService.info(`Plugin ${plugin.name} rechargé`);
        } catch (err) {
            const message = err instanceof Error ? err.message : 'Erreur inconnue';
            this.messageService.error(
                `Erreur lors du rechargement de ${plugin.name}: ${message}`
            );
        } finally {
            // Rafraîchir le statut pour afficher une éventuelle erreur de chargement
            await this.fetchPlugins().catch(err => console.warn('Rafraîchissement des plugins impossible:', err));
            this.busyPlugins.delete(plugin.name);
            this.update();
        }
    }

    /**
     * Ouvre le sélecteur de fichier pour installer un plugin depuis une archive zip.
     */
    installPluginFromArchive(): void {
        this.fileInputRef.current?.click();
    }

    /**
     * Sélection d'une archive .zip : installe le plugin puis recharge la liste.
     */
    protected async onInstallFileSelected(event: React.ChangeEvent<HTMLInputElement>): Promise<void> {
        const file = event.target.files?.[0];
        event.target.value = '';
        if (!file) {
            return;
        }

        this.loading = true;
        this.update();
        try {
            const result = await this.pluginsService.installPlugin(file);
            const message = result.message || `Plugin '${result.plugin_name}' installé`;
            if (result.warning) {
                this.messageService.warn(`${message} — ${result.warning}`);
            } else {
                this.messageService.info(message);
            }
        } catch (err) {
            this.messageService.error(err instanceof Error ? err.message : String(err));
        } finally {
            this.loading = false;
            await this.loadPlugins();
            this.update();
        }
    }

    /**
     * Assistant "nouveau plugin" : demande un nom et crée un squelette.
     */
    async createPlugin(): Promise<void> {
        const dialog = new SingleTextInputDialog({
            title: 'Nouveau plugin',
            placeholder: 'nom_du_plugin',
            confirmButtonLabel: 'Créer',
            validate: input => /^[a-z0-9_]{2,64}$/.test(input.trim())
                ? ''
                : 'snake_case attendu : minuscules, chiffres et underscores (2-64 caractères)',
        });
        const name = await dialog.open();
        if (!name) {
            return;
        }

        try {
            const result = await this.pluginsService.scaffoldPlugin({ name: name.trim() });
            this.messageService.info(result.message || `Plugin '${result.plugin_name}' créé`);
        } catch (err) {
            this.messageService.error(err instanceof Error ? err.message : String(err));
        }
        await this.loadPlugins();
        this.update();
    }

    /**
     * Supprime un plugin custom après confirmation.
     */
    protected async uninstallPlugin(plugin: Plugin): Promise<void> {
        const dialog = new ConfirmDialog({
            title: 'Supprimer le plugin',
            msg: `Supprimer définitivement le plugin custom '${plugin.name}' ?\nSon dossier et ses fichiers seront effacés.`,
            ok: Dialog.YES,
            cancel: Dialog.CANCEL,
        });
        if (!await dialog.open()) {
            return;
        }

        this.busyPlugins.add(plugin.name);
        this.update();
        try {
            await this.pluginsService.uninstallPlugin(plugin.name);
            this.messageService.info(`Plugin ${plugin.name} supprimé`);
        } catch (err) {
            this.messageService.error(err instanceof Error ? err.message : String(err));
        } finally {
            this.busyPlugins.delete(plugin.name);
            await this.loadPlugins();
            this.update();
        }
    }

    /**
     * Retourne les deux derniers segments d'un chemin de dossier.
     */
    protected lastPathSegments(path: string): string {
        const segments = path.split(/[\\/]/).filter(Boolean);
        return segments.slice(-2).join('/');
    }
    
    /**
     * Rendu du widget.
     */
    protected render(): React.ReactNode {
        return (
            <div className="mysterai-plugins-browser">
                {/* Le sélecteur d'archive reste rendu même si la toolbar
                    principale est désormais dans la barre d'onglet Theia. */}
                <input
                    ref={this.fileInputRef}
                    type="file"
                    accept=".zip"
                    style={{ display: 'none' }}
                    onChange={e => this.onInstallFileSelected(e)}
                />
                {this.renderFilters()}
                {this.renderDiscoveryErrors()}
                {this.renderContent()}
            </div>
        );
    }
    
    /**
     * Rendu des filtres.
     */
    protected renderFilters(): React.ReactNode {
        return (
            <div className="plugins-filters">
                {/* La recherche reste toujours visible ; les selects de filtre
                    sont repliables pour économiser l'espace vertical. */}
                <div className="filter-search-row">
                    <input
                        type="text"
                        className="theia-input"
                        aria-label="Rechercher un plugin"
                        placeholder="Nom, description, catégorie..."
                        value={this.searchQuery}
                        onChange={this.handleSearchChange}
                        disabled={this.loading}
                    />
                    <button
                        type="button"
                        className={`theia-button secondary filter-toggle-button${this.hasActiveSelectFilter() ? ' active' : ''}`}
                        aria-expanded={this.filtersExpanded}
                        title={this.filtersExpanded ? 'Masquer les filtres' : 'Afficher les filtres'}
                        aria-label="Afficher ou masquer les filtres"
                        onClick={this.handleToggleFilters}
                    >
                        <i className="fa fa-filter" aria-hidden="true" />
                    </button>
                    {this.hasActiveFilters() && (
                        <button
                            type="button"
                            className="theia-button secondary filter-reset-button"
                            title="Réinitialiser la recherche et les filtres"
                            aria-label="Réinitialiser la recherche et les filtres"
                            onClick={this.handleResetFilters}
                        >
                            <i className="fa fa-times" aria-hidden="true" />
                        </button>
                    )}
                    <div className="plugins-count">
                        {this.filteredPlugins.length} / {this.plugins.length} plugins
                    </div>
                </div>

                {this.filtersExpanded && (
                    <React.Fragment>
                        <div className="filter-group">
                            <label htmlFor="plugins-browser-filter-source">Source:</label>
                            <select
                                id="plugins-browser-filter-source"
                                className="theia-select"
                                value={this.sourceFilter}
                                onChange={this.handleSourceFilterChange}
                                disabled={this.loading}
                            >
                                <option value="all">Tous</option>
                                <option value="official">Official</option>
                                <option value="custom">Custom</option>
                            </select>
                        </div>

                        <div className="filter-group">
                            <label htmlFor="plugins-browser-filter-category">Catégorie:</label>
                            <select
                                id="plugins-browser-filter-category"
                                className="theia-select"
                                value={this.categoryFilter}
                                onChange={this.handleCategoryFilterChange}
                                disabled={this.loading}
                            >
                                <option value="all">Toutes</option>
                                {this.availableCategories.map(cat => (
                                    <option key={cat} value={cat}>{cat} ({this.categoryCounts.get(cat) ?? 0})</option>
                                ))}
                            </select>
                        </div>

                        <div className="filter-group">
                            <label htmlFor="plugins-browser-filter-status">Statut:</label>
                            <select
                                id="plugins-browser-filter-status"
                                className="theia-select"
                                value={this.enabledFilter}
                                onChange={this.handleEnabledFilterChange}
                                disabled={this.loading}
                            >
                                <option value="all">Tous</option>
                                <option value="enabled">Activés</option>
                                <option value="disabled">Désactivés</option>
                            </select>
                        </div>
                    </React.Fragment>
                )}
            </div>
        );
    }
    
    /**
     * Rendu du panneau des erreurs de découverte (dossiers de plugins
     * ignorés car non enregistrés ou en double).
     */
    protected renderDiscoveryErrors(): React.ReactNode {
        const discoveryErrors = this.status?.discovery_errors;
        const entries = discoveryErrors ? Object.entries(discoveryErrors) : [];
        if (entries.length === 0) {
            return undefined;
        }

        return (
            <details className="plugins-discovery-errors">
                <summary>
                    <i className="fa fa-exclamation-triangle" aria-hidden="true" />
                    {entries.length} dossier(s) de plugin ignoré(s)
                </summary>
                <ul>
                    {entries.map(([dirPath, message]) => (
                        <li key={dirPath}>
                            <code title={dirPath}>{this.lastPathSegments(dirPath)}</code> {message}
                        </li>
                    ))}
                </ul>
            </details>
        );
    }

    /**
     * Rendu du contenu principal.
     */
    protected renderContent(): React.ReactNode {
        if (this.loading) {
            return (
                <div className="plugins-loading">
                    <i className="fa fa-spinner fa-spin" />
                    <p>Chargement des plugins...</p>
                </div>
            );
        }
        
        if (this.error) {
            return (
                <div className="plugins-error">
                    <i className="fa fa-exclamation-triangle" />
                    <p>{this.error}</p>
                    <button className="theia-button" onClick={() => this.loadPlugins()}>
                        Réessayer
                    </button>
                </div>
            );
        }
        
        if (this.filteredPlugins.length === 0) {
            return (
                <div className="plugins-empty">
                    <i className="fa fa-puzzle-piece" />
                    <p>Aucun plugin trouvé</p>
                    {this.plugins.length > 0 && (
                        <p className="hint">Essayez de modifier les filtres</p>
                    )}
                </div>
            );
        }
        
        // Le groupement par catégorie principale n'a de sens qu'en l'absence
        // de filtre de catégorie et de recherche : le filtre de catégorie
        // matche TOUTES les catégories d'un plugin, pas seulement la principale.
        if (this.isGroupedView()) {
            return this.renderGroupedPlugins();
        }

        const sortedPlugins = [...this.filteredPlugins].sort((a, b) => a.name.localeCompare(b.name));
        return (
            <div className="plugins-list">
                {sortedPlugins.map(plugin => this.renderPluginItem(plugin))}
            </div>
        );
    }

    /**
     * Indique si la liste doit être affichée groupée par catégorie principale.
     */
    protected isGroupedView(): boolean {
        return this.categoryFilter === 'all' && !this.searchQuery.trim();
    }

    /**
     * Replie ou déplie un groupe de catégorie.
     */
    protected toggleCategoryCollapsed(category: string): void {
        if (this.collapsedCategories.has(category)) {
            this.collapsedCategories.delete(category);
        } else {
            this.collapsedCategories.add(category);
        }
        this.update();
        this.persistViewState();
    }

    /**
     * Rendu de la liste groupée par catégorie principale, avec en-têtes repliables.
     */
    protected renderGroupedPlugins(): React.ReactNode {
        // Regroupement sur la catégorie principale (première catégorie),
        // avec repli sur « Sans catégorie » pour les plugins sans catégorie.
        const groups = new Map<string, Plugin[]>();
        for (const plugin of this.filteredPlugins) {
            const category = plugin.category || 'Sans catégorie';
            const group = groups.get(category);
            if (group) {
                group.push(plugin);
            } else {
                groups.set(category, [plugin]);
            }
        }

        const sortedCategories = Array.from(groups.keys()).sort((a, b) => a.localeCompare(b));

        return (
            <div className="plugins-list">
                {sortedCategories.map(category => {
                    const groupPlugins = groups.get(category)!.sort((a, b) => a.name.localeCompare(b.name));
                    const collapsed = this.collapsedCategories.has(category);
                    return (
                        <div key={category} className="plugin-group">
                            <button
                                type="button"
                                className="plugin-group-header"
                                aria-expanded={!collapsed}
                                onClick={() => this.toggleCategoryCollapsed(category)}
                            >
                                <i
                                    className={`fa ${collapsed ? 'fa-chevron-right' : 'fa-chevron-down'}`}
                                    aria-hidden="true"
                                />
                                <span className="plugin-group-name">{category}</span>
                                <span className="plugin-group-count">{groupPlugins.length}</span>
                            </button>
                            {!collapsed && groupPlugins.map(plugin => this.renderPluginItem(plugin))}
                        </div>
                    );
                })}
            </div>
        );
    }
    
    /**
     * Rendu d'un élément de plugin sous forme de ligne compacte :
     * ligne 1 = statut, nom, version, indicateurs et actions ;
     * ligne 2 = description tronquée (une seule ligne, texte complet en tooltip) ;
     * erreurs et dépendances manquantes affichées en entier en dessous.
     */
    protected renderPluginItem(plugin: Plugin): React.ReactNode {
        const isOfficial = plugin.source === 'official';
        const isEnabled = plugin.enabled === true;
        const pluginError = this.status?.plugins[plugin.name]?.error;
        const missingDeps = this.status?.plugins[plugin.name]?.missing_dependencies;
        const usage = this.status?.plugins[plugin.name]?.usage;
        const hasWarning = !pluginError && !!missingDeps && missingDeps.length > 0;
        const isBusy = this.busyPlugins.has(plugin.name);
        const isLoaded = this.status?.plugins[plugin.name]?.loaded === true;
        const usageDescription = usage && usage.executions > 0
            ? `${usage.executions} exécution(s) · ` +
              `${usage.errors} erreur(s) · ` +
              `${usage.avg_execution_time_ms} ms en moyenne`
            : undefined;

        return (
            <div
                key={plugin.name}
                className={`plugin-item ${!isEnabled ? 'disabled' : ''} ${pluginError ? 'has-error' : ''} ${hasWarning ? 'has-warning' : ''}`}
                onClick={() => this.handlePluginClick(plugin)}
            >
                <div className="plugin-row">
                    <div className="plugin-status">
                        {isEnabled ? (
                            <i className="fa fa-check-circle enabled-icon" title="Activé" role="img" aria-label="Activé" />
                        ) : (
                            <i className="fa fa-circle-o disabled-icon" title="Désactivé" role="img" aria-label="Désactivé" />
                        )}
                    </div>
                    <div className="plugin-name">
                        <button
                            type="button"
                            className="plugin-name-button"
                            title={plugin.author ? `${plugin.name} — par ${plugin.author}` : undefined}
                        >
                            {plugin.name}
                        </button>
                        <span className="plugin-version">v{plugin.version}</span>
                        {/* Indicateur discret de la provenance (officiel / custom) */}
                        <span
                            className={`plugin-source-indicator ${isOfficial ? 'official' : 'custom'}`}
                            title={isOfficial ? 'Plugin officiel' : 'Plugin custom'}
                            role="img"
                            aria-label={isOfficial ? 'Plugin officiel' : 'Plugin custom'}
                        >
                            <i className={`fa ${isOfficial ? 'fa-star' : 'fa-user'}`} aria-hidden="true" />
                        </span>
                    </div>

                    {/* Indicateurs de ressources et d'état */}
                    <div className="plugin-indicators">
                        {isLoaded && (
                            <span className="indicator" title="Chargé en mémoire" role="img" aria-label="Chargé en mémoire">
                                <i className="fa fa-bolt" aria-hidden="true" />
                            </span>
                        )}
                        {usage && usage.executions > 0 && (
                            <span
                                className="indicator plugin-usage"
                                title={usageDescription}
                                role="img"
                                aria-label={usageDescription}
                            >
                                <i className="fa fa-bar-chart" aria-hidden="true" />
                                {` ${usage.executions}`}
                            </span>
                        )}
                        {plugin.heavy_cpu && (
                            <span className="indicator" title="Gourmand en CPU" role="img" aria-label="Gourmand en CPU">
                                <i className="fa fa-microchip" aria-hidden="true" />
                            </span>
                        )}
                        {plugin.needs_network && (
                            <span className="indicator" title="Nécessite le réseau" role="img" aria-label="Nécessite le réseau">
                                <i className="fa fa-wifi" aria-hidden="true" />
                            </span>
                        )}
                        {plugin.needs_filesystem && (
                            <span className="indicator" title="Accès fichiers" role="img" aria-label="Accès fichiers">
                                <i className="fa fa-folder-open" aria-hidden="true" />
                            </span>
                        )}
                    </div>

                    <div className="plugin-actions" onClick={e => e.stopPropagation()}>
                        <button
                            type="button"
                            className="theia-button secondary plugin-action-button"
                            title="Recharger le plugin"
                            aria-label={`Recharger le plugin ${plugin.name}`}
                            disabled={isBusy || !isEnabled}
                            onClick={() => this.reloadPlugin(plugin)}
                        >
                            <i className={`fa fa-refresh${isBusy ? ' fa-spin' : ''}`} aria-hidden="true" />
                        </button>
                        {plugin.source === 'custom' && (
                            <button
                                type="button"
                                className="theia-button secondary plugin-action-button plugin-delete-button"
                                title="Supprimer le plugin custom"
                                aria-label={`Supprimer le plugin ${plugin.name}`}
                                disabled={isBusy}
                                onClick={() => this.uninstallPlugin(plugin)}
                            >
                                <i className="fa fa-trash" aria-hidden="true" />
                            </button>
                        )}
                        <label
                            className="plugin-toggle"
                            title={isEnabled ? 'Désactiver le plugin' : 'Activer le plugin'}
                        >
                            <input
                                type="checkbox"
                                role="switch"
                                checked={isEnabled}
                                disabled={isBusy}
                                aria-label={`${isEnabled ? 'Désactiver' : 'Activer'} le plugin ${plugin.name}`}
                                onChange={() => this.togglePluginEnabled(plugin)}
                            />
                            <span className="plugin-toggle-track" aria-hidden="true" />
                        </label>
                    </div>
                </div>

                {plugin.description && (
                    <div className="plugin-description" title={plugin.description}>
                        {plugin.description}
                    </div>
                )}

                {pluginError && (
                    <div className="plugin-error-message" role="status">
                        <i className="fa fa-exclamation-triangle" aria-hidden="true" />
                        {pluginError}
                    </div>
                )}

                {missingDeps && missingDeps.length > 0 && (
                    <div className="plugin-warning-message" role="status">
                        <i className="fa fa-exclamation-circle" aria-hidden="true" />
                        {`Dépendance(s) manquante(s) : ${missingDeps.join(', ')}`}
                    </div>
                )}
            </div>
        );
    }
}
