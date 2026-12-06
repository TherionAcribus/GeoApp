/**
 * Module frontend Theia pour l'extension MysterAI Plugins.
 * 
 * Ce module configure l'injection de dépendances et enregistre
 * les services nécessaires à la gestion des plugins.
 */

import { ContainerModule } from '@theia/core/shared/inversify';
import { WidgetFactory, bindViewContribution, FrontendApplicationContribution } from '@theia/core/lib/browser';
import { TabBarToolbarContribution } from '@theia/core/lib/browser/shell/tab-bar-toolbar';
import { CommandContribution, MenuContribution } from '@theia/core/lib/common';

import { PluginsService } from '../common/plugin-protocol';
import { TasksService } from '../common/task-protocol';
import { PluginsServiceImpl } from './services/plugins-service';
import { GeoAppAiScorerModelResolver } from './services/ai-scorer-model-resolver';
import { TasksServiceImpl } from './services/tasks-service';
import { BatchPluginService } from './services/batch-plugin-service';
import { PluginsBrowserWidget } from './plugins-browser-widget';
import { PluginExecutorWidget } from './plugin-executor-widget';
import { BatchPluginExecutorWidget } from './batch-plugin-executor-widget';
import { PluginsBrowserContribution, PluginExecutorContribution, PluginsFrontendApplicationContribution } from './plugins-contribution';
import { PluginToolsManager } from './plugin-tools-manager';
import { PluginTabsManager } from './plugin-tabs-manager';
import { GridPuzzleWorkbenchWidget } from './grid-puzzle-workbench-widget';
import { GridPuzzleWorkbenchContribution } from './grid-puzzle-workbench-contribution';

import './style/plugins-browser.css';
import './style/plugin-executor.css';
import './style/grid-puzzle-workbench.css';

export default new ContainerModule(bind => {
    // Services de communication avec l'API
    bind(PluginsService).to(PluginsServiceImpl).inSingletonScope();
    bind(PluginsServiceImpl).toSelf().inSingletonScope();
    bind(GeoAppAiScorerModelResolver).toSelf().inSingletonScope();
    bind(TasksService).to(TasksServiceImpl).inSingletonScope();
    bind(TasksServiceImpl).toSelf().inSingletonScope();
    bind(BatchPluginService).to(BatchPluginService).inSingletonScope();
    
    // Widget Plugins Browser
    bind(PluginsBrowserWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: PluginsBrowserWidget.ID,
        createWidget: () => ctx.container.get<PluginsBrowserWidget>(PluginsBrowserWidget)
    })).inSingletonScope();
    
    // Widget Plugin Executor
    bind(PluginExecutorWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: PluginExecutorWidget.ID,
        createWidget: (options?: any) => {
            const widget = ctx.container.get<PluginExecutorWidget>(PluginExecutorWidget);
            if (options?.instanceId) {
                widget.id = `${PluginExecutorWidget.ID}#${options.instanceId}`;
            }
            return widget;
        }
    })).inSingletonScope();
    
    // Widget Batch Plugin Executor
    bind(BatchPluginExecutorWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: BatchPluginExecutorWidget.ID,
        createWidget: () => ctx.container.get<BatchPluginExecutorWidget>(BatchPluginExecutorWidget)
    })).inSingletonScope();

    // Widget atelier de grilles
    bind(GridPuzzleWorkbenchWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: GridPuzzleWorkbenchWidget.ID,
        createWidget: () => ctx.container.get<GridPuzzleWorkbenchWidget>(GridPuzzleWorkbenchWidget)
    })).inSingletonScope();
    
    // Gestionnaire centralisé des onglets de Plugin Executor
    bind(PluginTabsManager).toSelf().inSingletonScope().onActivation((context, manager) => {
        manager.setWidgetCreator(() => {
            const child = context.container.createChild();
            return child.get(PluginExecutorWidget);
        });
        return manager;
    });

    // Contributions
    // bindViewContribution already registers command and menu contributions
    bindViewContribution(bind, PluginsBrowserContribution);
    bind(TabBarToolbarContribution).toService(PluginsBrowserContribution);
    
    bindViewContribution(bind, PluginExecutorContribution);

    bindViewContribution(bind, GridPuzzleWorkbenchContribution);
    
    bind(FrontendApplicationContribution).to(PluginsFrontendApplicationContribution).inSingletonScope();
    bind(PluginToolsManager).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(PluginToolsManager);
});
