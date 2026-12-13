/********************************************************************************
 * Copyright (C) 2021 Ericsson and others.
 *
 * This program and the accompanying materials are made available under the
 * terms of the MIT License, which is available in the project root.
 *
 * SPDX-License-Identifier: MIT
 ********************************************************************************/

import { inject, injectable } from '@theia/core/shared/inversify';
import { CommonMenus } from '@theia/core/lib/browser/common-frontend-contribution';
import { ApplicationShell, FrontendApplicationContribution } from '@theia/core/lib/browser';
import { Command, CommandContribution, CommandRegistry } from '@theia/core/lib/common/command';
import { MAIN_MENU_BAR, MenuContribution, MenuModelRegistry, MenuPath } from '@theia/core/lib/common/menu';
import { ThemeService } from '@theia/core/lib/browser/theming';
import { StatusBar, StatusBarAlignment } from '@theia/core/lib/browser/status-bar/status-bar';
import { WindowService } from '@theia/core/lib/browser/window/window-service';

const MENU_BAR_NODES_TO_REMOVE = [
    '3_selection',
    '5_go',
    '6_debug',
    '7_terminal',
];

const GEOAPP_MENU_GROUPS: [string, string, [string, string][]][] = [
    ['3_zones', 'Zones', [
        ['zones:open', 'Mes zones'],
        ['geoapp.globalSearch.open', 'Recherche globale'],
        ['geoapp.archive.manager.open', 'Archives'],
    ]],
    ['3_zones_map', 'Carte', [
        ['geoapp.map.toggle', 'Carte générale'],
        ['geoapp.mapManager.open', 'Mes cartes'],
    ]],
    ['3_zones_tools', 'Outils', [
        ['geoapp.universalSearch.open', 'Recherche universelle'],
        ['geoapp.tasks.open', 'Centre de tâches'],
        ['plugins.openBrowser', 'Plugins'],
        ['alphabets.openList', 'Alphabets'],
        ['geoapp.calculator.open', 'Calculatrice'],
        ['geoapp.ai.setup.open', 'Configurer l’IA'],
    ]],
    ['3_zones_trips', 'Sorties', [
        ['geoapp.outing.plan.open', 'Checklist de sortie'],
        ['geoapp.gpsVisits.open', 'Visites GPS'],
        ['geoapp.friends.open', 'Amis'],
    ]],
];

const SIDEBAR_WIDGET_IDS_TO_HIDE = new Set([
    'explorer-view-container',
    'scm-view-container',
    'search-view-container',
    'test-view-container',
    // Vues techniques natives inutiles dans GeoApp :
    // Extensions (vsx-registry), Debug, Outline (barre droite).
    'vsx-extensions-view-container',
    'debug',
    'outline-view',
]);

@injectable()
export class GeoAppMenuCleanupContribution implements FrontendApplicationContribution {

    @inject(MenuModelRegistry)
    protected readonly menuRegistry: MenuModelRegistry;

    @inject(ApplicationShell)
    protected readonly shell: ApplicationShell;

    @inject(ThemeService)
    protected readonly themes: ThemeService;

    @inject(StatusBar)
    protected readonly statusBar: StatusBar;

    initialize(): void {
        this.themes.register({
            id: 'geoapp-expedition',
            label: 'GeoApp — Expédition',
            type: 'dark',
            editorTheme: 'dark-theia',
            activate: () => document.documentElement.classList.add('geoapp-expedition'),
            deactivate: () => document.documentElement.classList.remove('geoapp-expedition'),
        });
        this.themes.register({
            id: 'geoapp-expedition-light',
            label: 'GeoApp — Expédition claire',
            type: 'light',
            editorTheme: 'light-theia',
            activate: () => document.documentElement.classList.add('geoapp-expedition-light'),
            deactivate: () => document.documentElement.classList.remove('geoapp-expedition-light'),
        });
    }

    onStart(): void {
        this.removeMenuBarItems();
        this.registerGeoAppMenus();
        this.setupSidebarCleanup();
        this.statusBar.setElement('geoapp-search', {
            alignment: StatusBarAlignment.LEFT,
            priority: 100,
            text: '$(search) Rechercher',
            tooltip: 'Recherche universelle (Ctrl+Alt+K)',
            command: 'geoapp.universalSearch.open',
            accessibilityInformation: {
                label: 'Rechercher dans GeoApp (Ctrl+Alt+K)',
                role: 'button'
            },
        });
    }

    protected removeMenuBarItems(): void {
        for (const id of MENU_BAR_NODES_TO_REMOVE) {
            this.menuRegistry.unregisterMenuAction(id, MAIN_MENU_BAR);
        }
    }

    protected registerGeoAppMenus(): void {
        for (const [id, title, items] of GEOAPP_MENU_GROUPS) {
            const path = [...MAIN_MENU_BAR, id];
            this.menuRegistry.registerSubmenu(path, title);
            items.forEach(([commandId, label], i) =>
                this.menuRegistry.registerMenuAction([...path, 'actions'], { commandId, label, order: String(i) })
            );
        }
    }

    protected setupSidebarCleanup(): void {
        this.shell.onDidAddWidget(widget => {
            if (SIDEBAR_WIDGET_IDS_TO_HIDE.has(widget.id)) {
                setTimeout(() => widget.close(), 0);
            }
        });
        // Outline vit dans le panneau droit : couvrir les deux barres.
        for (const area of ['left', 'right'] as const) {
            for (const widget of this.shell.getWidgets(area)) {
                if (SIDEBAR_WIDGET_IDS_TO_HIDE.has(widget.id)) {
                    widget.close();
                }
            }
        }
    }
}

export namespace TheiaIDEMenus {
    export const THEIA_IDE_HELP: MenuPath = [...CommonMenus.HELP, 'theia-ide'];
}
export namespace TheiaIDECommands {
    export const CATEGORY = 'TheiaIDE';
    export const REPORT_ISSUE: Command = {
        id: 'theia-ide:report-issue',
        category: CATEGORY,
        label: 'Report Issue'
    };
    export const DOCUMENTATION: Command = {
        id: 'theia-ide:documentation',
        category: CATEGORY,
        label: 'Documentation'
    };
}

@injectable()
export class TheiaIDEContribution implements CommandContribution, MenuContribution {

    @inject(WindowService)
    protected readonly windowService: WindowService;

    static REPORT_ISSUE_URL = 'https://github.com/eclipse-theia/theia-ide/issues/new?assignees=&labels=&template=bug_report.md';
    static DOCUMENTATION_URL = 'https://theia-ide.org/docs/user_getting_started/';

    registerCommands(commandRegistry: CommandRegistry): void {
        commandRegistry.registerCommand(TheiaIDECommands.REPORT_ISSUE, {
            execute: () => this.windowService.openNewWindow(TheiaIDEContribution.REPORT_ISSUE_URL, { external: true })
        });
        commandRegistry.registerCommand(TheiaIDECommands.DOCUMENTATION, {
            execute: () => this.windowService.openNewWindow(TheiaIDEContribution.DOCUMENTATION_URL, { external: true })
        });
    }

    registerMenus(menus: MenuModelRegistry): void {
        menus.registerMenuAction(TheiaIDEMenus.THEIA_IDE_HELP, {
            commandId: 'geoapp.documentation.open',
            label: 'Documentation GeoApp',
            order: '1'
        });
    }
}
