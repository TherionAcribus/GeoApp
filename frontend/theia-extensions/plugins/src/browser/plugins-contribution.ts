/**
 * Contribution Theia pour l'extension Plugins.
 * 
 * Ce fichier enregistre les widgets, commandes, keybindings et menus
 * dans l'interface Theia.
 */

import { injectable, inject } from '@theia/core/shared/inversify';
import { CommandContribution, CommandRegistry, MenuContribution, MenuModelRegistry } from '@theia/core/lib/common';
import { AbstractViewContribution, FrontendApplicationContribution } from '@theia/core/lib/browser';
import { TabBarToolbarContribution, TabBarToolbarRegistry } from '@theia/core/lib/browser/shell/tab-bar-toolbar';
import { Disposable, MessageService } from '@theia/core';
import { PluginsBrowserWidget } from './plugins-browser-widget';
import { PluginExecutorWidget, GeocacheContext } from './plugin-executor-widget';
import { CommonMenus } from '@theia/core/lib/browser';
import { PluginToolsManager } from './plugin-tools-manager';
import { PluginTabsManager } from './plugin-tabs-manager';
import { GridPuzzleWorkbenchContribution } from './grid-puzzle-workbench-contribution';

/**
 * Commandes disponibles pour l'extension Plugins.
 */
export namespace PluginsCommands {
    export const GRID_PUZZLE_SOLVER_PLUGIN = 'grid_puzzle_solver';

    export const OPEN_PLUGINS_BROWSER = {
        id: 'plugins.openBrowser',
        label: 'Plugins: Ouvrir le navigateur de plugins'
    };
    
    export const REFRESH_PLUGINS = {
        id: 'plugins.refresh',
        label: 'Plugins: Rafraîchir la liste',
        iconClass: 'fa fa-refresh'
    };
    
    export const DISCOVER_PLUGINS = {
        id: 'plugins.discover',
        label: 'Plugins: Redécouvrir les plugins',
        iconClass: 'fa fa-search'
    };

    export const INSTALL_PLUGIN_ARCHIVE = {
        id: 'plugins.installArchive',
        label: 'Plugins: Installer depuis une archive zip',
        iconClass: 'fa fa-upload'
    };

    export const SCAFFOLD_PLUGIN = {
        id: 'plugins.scaffold',
        label: 'Plugins: Créer un nouveau plugin',
        iconClass: 'fa fa-plus'
    };

    export const OPEN_PLUGIN_EXECUTOR = {
        id: 'plugins.openExecutor',
        label: 'Plugins: Exécuter un plugin'
    };

    export const CHECK_TOOLS_STATUS = {
        id: 'plugins.checkTools',
        label: 'Plugins: Vérifier le statut des tools IA'
    };
}

/**
 * Contribution pour le widget Plugins Browser.
 */
@injectable()
export class PluginsBrowserContribution extends AbstractViewContribution<PluginsBrowserWidget> implements TabBarToolbarContribution {

    @inject(MessageService)
    protected readonly messages!: MessageService;

    constructor(
        @inject(PluginToolsManager) protected readonly pluginToolsManager: PluginToolsManager
    ) {
        super({
            widgetId: PluginsBrowserWidget.ID,
            widgetName: PluginsBrowserWidget.LABEL,
            defaultWidgetOptions: {
                area: 'left',
                rank: 400  // Après explorer, avant debug
            },
            toggleCommandId: PluginsCommands.OPEN_PLUGINS_BROWSER.id
        });
    }
    
    /**
     * Enregistre les commandes.
     */
    registerCommands(registry: CommandRegistry): void {
        super.registerCommands(registry);
        
        // Commande pour rafraîchir
        registry.registerCommand(PluginsCommands.REFRESH_PLUGINS, {
            execute: () => {
                const widget = this.tryGetWidget();
                if (widget) {
                    widget.refresh();
                }
                void this.pluginToolsManager.refreshTools({ silent: true });
            },
            isEnabled: () => this.tryGetWidget() !== undefined
        });
        
        // Commande pour redécouvrir
        registry.registerCommand(PluginsCommands.DISCOVER_PLUGINS, {
            execute: () => {
                const widget = this.tryGetWidget();
                if (widget) {
                    widget.discoverPlugins();
                }
                void this.pluginToolsManager.refreshTools({ silent: true });
            },
            isEnabled: () => this.tryGetWidget() !== undefined
        });

        // Commande pour installer un plugin depuis une archive zip
        registry.registerCommand(PluginsCommands.INSTALL_PLUGIN_ARCHIVE, {
            execute: () => {
                const widget = this.tryGetWidget();
                if (widget) {
                    widget.installPluginFromArchive();
                }
            },
            isEnabled: () => this.tryGetWidget() !== undefined
        });

        // Commande pour créer le squelette d'un nouveau plugin
        registry.registerCommand(PluginsCommands.SCAFFOLD_PLUGIN, {
            execute: () => {
                const widget = this.tryGetWidget();
                if (widget) {
                    void widget.createPlugin();
                }
            },
            isEnabled: () => this.tryGetWidget() !== undefined
        });

        // Commande pour vérifier le statut des tools IA
        registry.registerCommand(PluginsCommands.CHECK_TOOLS_STATUS, {
            execute: () => {
                const status = this.pluginToolsManager.getToolsStatus();
                this.pluginToolsManager.logToolsStatus();

                if (status.total === 0) {
                    this.messages.error('Aucun tool IA enregistré - vérifiez que les plugins sont actifs');
                } else {
                    this.messages.info(`${status.total} tools IA actifs: ${status.names.join(', ')}`);
                }
            }
        });
    }
    
    /**
     * Enregistre les actions affichées dans la barre d'onglet du panneau.
     * Sans `group`, Theia les rend inline dans la zone de navigation.
     */
    async registerToolbarItems(toolbar: TabBarToolbarRegistry): Promise<void> {
        toolbar.registerItem({
            id: `${PluginsCommands.REFRESH_PLUGINS.id}.toolbar`,
            command: PluginsCommands.REFRESH_PLUGINS.id,
            tooltip: 'Rafraîchir la liste',
            priority: 0,
            isVisible: widget => widget instanceof PluginsBrowserWidget
        });
        toolbar.registerItem({
            id: `${PluginsCommands.DISCOVER_PLUGINS.id}.toolbar`,
            command: PluginsCommands.DISCOVER_PLUGINS.id,
            tooltip: 'Redécouvrir les plugins',
            priority: 1,
            isVisible: widget => widget instanceof PluginsBrowserWidget
        });
        toolbar.registerItem({
            id: `${PluginsCommands.INSTALL_PLUGIN_ARCHIVE.id}.toolbar`,
            command: PluginsCommands.INSTALL_PLUGIN_ARCHIVE.id,
            tooltip: 'Installer depuis une archive zip',
            priority: 2,
            isVisible: widget => widget instanceof PluginsBrowserWidget
        });
        toolbar.registerItem({
            id: `${PluginsCommands.SCAFFOLD_PLUGIN.id}.toolbar`,
            command: PluginsCommands.SCAFFOLD_PLUGIN.id,
            tooltip: 'Créer un nouveau plugin',
            priority: 3,
            isVisible: widget => widget instanceof PluginsBrowserWidget
        });
    }

    /**
     * Enregistre les menus.
     */
    registerMenus(menus: MenuModelRegistry): void {
        // Pas de super.registerMenus : la classe de base ajouterait déjà
        // OPEN_PLUGINS_BROWSER à VIEW_VIEWS (sans order) — doublon.
        menus.registerMenuAction(CommonMenus.VIEW_VIEWS, {
            commandId: PluginsCommands.OPEN_PLUGINS_BROWSER.id,
            label: 'Plugins Browser',
            order: '5'
        });
    }
}

/**
 * Contribution pour le widget Plugin Executor.
 */
@injectable()
export class PluginExecutorContribution extends AbstractViewContribution<PluginExecutorWidget> implements Disposable {

    private readonly openPluginEventListener: EventListener = event => {
        const { pluginName } = (event as CustomEvent).detail;
        if (pluginName) {
            this.openWithPlugin(pluginName);
        }
    };

    constructor(
        @inject(PluginTabsManager) protected readonly pluginTabsManager: PluginTabsManager,
        @inject(GridPuzzleWorkbenchContribution) protected readonly gridPuzzleWorkbenchContribution: GridPuzzleWorkbenchContribution
    ) {
        super({
            widgetId: PluginExecutorWidget.ID,
            widgetName: PluginExecutorWidget.LABEL,
            defaultWidgetOptions: {
                area: 'main'
            },
            toggleCommandId: PluginsCommands.OPEN_PLUGIN_EXECUTOR.id
        });

        // Écouter l'événement d'ouverture de plugin depuis la recherche globale
        if (typeof window !== 'undefined') {
            window.addEventListener('geoapp-open-plugin', this.openPluginEventListener);
        }
    }

    /**
     * Retire le listener global si la contribution est un jour libérée.
     */
    dispose(): void {
        if (typeof window !== 'undefined') {
            window.removeEventListener('geoapp-open-plugin', this.openPluginEventListener);
        }
    }

    /**
     * Ouvre l'executor en MODE GEOCACHE avec un contexte de géocache.
     * Utilisé quand l'utilisateur clique "Analyser" depuis GeocacheDetailsWidget.
     */
    async openWithContext(
        context: GeocacheContext,
        pluginName?: string,
        autoExecute: boolean = false,
        forceDuplicate: boolean = false
    ): Promise<void> {
        if (pluginName === PluginsCommands.GRID_PUZZLE_SOLVER_PLUGIN) {
            await this.gridPuzzleWorkbenchContribution.openWithContext(context);
            return;
        }

        await this.pluginTabsManager.openForGeocache({
            context,
            pluginName,
            autoExecute,
            forceDuplicate
        });
    }
    
    /**
     * Ouvre l'executor en MODE PLUGIN avec un plugin pré-sélectionné.
     * Utilisé quand l'utilisateur clique sur un plugin dans le PluginsBrowserWidget.
     */
    async openWithPlugin(pluginName: string): Promise<void> {
        if (pluginName === PluginsCommands.GRID_PUZZLE_SOLVER_PLUGIN) {
            await this.gridPuzzleWorkbenchContribution.openView({ activate: true });
            return;
        }

        await this.pluginTabsManager.openPlugin({ pluginName });
    }
}

/**
 * Contribution pour initialiser l'extension au démarrage.
 */
@injectable()
export class PluginsFrontendApplicationContribution implements FrontendApplicationContribution {
    
    onStart(): void {
        // Hook pour initialisation au démarrage si nécessaire
    }
}
