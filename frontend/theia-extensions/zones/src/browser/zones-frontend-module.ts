import { ContainerModule } from '@theia/core/shared/inversify';
import { FrontendApplicationContribution, WidgetFactory, bindViewContribution } from '@theia/core/lib/browser';
import { CommandContribution, MenuContribution } from '@theia/core/lib/common';
import { bindRootContributionProvider } from '@theia/core/lib/common/contribution-provider';
import { ZonesTreeWidget } from './zones-tree-widget';
import { ActivityWidget } from './activity-widget';
import { ActivityContribution } from './activity-contribution';
import { PendingCoordinatePushStartupContribution } from './pending-coordinate-push-contribution';
import { NoteImageUrlContribution } from './note-image-url-contribution';
import { ZonesFrontendContribution } from './zones-frontend-contribution';
import { ZonesCommandContribution } from './zones-command-contribution';
import { ZoneGeocachesWidget } from './zone-geocaches-widget';
import { GeocacheDetailsWidget } from './geocache-details-widget';
import { GeocacheLogsWidget } from './geocache-logs-widget';
import { GeocacheDetailsTracker } from './geocache-details-tracker';
import { GeocacheLogsFetchService } from './geocache-logs-fetch-service';
import { GeocacheLogsAnalysisService } from './geocache-logs-analysis-service';
import { GeocacheLogImagesService } from './geocache-log-images-service';
import { GeocacheLogEditorWidget } from './geocache-log-editor-widget';
import { GeocacheNotesWidget } from './geocache-notes-widget';
import { MapWidget } from './map/map-widget';
import { MapService } from './map/map-service';
import { MapWidgetFactory } from './map/map-widget-factory';
import { MapManagerWidget } from './map/map-manager-widget';
import { GeocacheTabsManager } from './geocache-tabs-manager';
import { GeocacheLogEditorTabsManager } from './geocache-log-editor-tabs-manager';
import { GeocacheImageEditorWidget } from './geocache-image-editor-widget';
import { GeocacheImageEditorTabsManager } from './geocache-image-editor-tabs-manager';
import { GeocacheImageEditorFrontendContribution } from './geocache-image-editor-frontend-contribution';
import { GeocacheStegWorkshopWidget } from './geocache-steg-workshop-widget';
import { GeocacheStegWorkshopContribution } from './geocache-steg-workshop-contribution';
import { ZoneTabsManager } from './zone-tabs-manager';
import { CheckerToolsManager } from './checker-tools-manager';
import { FoundCoordinatesToolsManager } from './found-coordinates-tools-manager';
import { GeocacheListingToolsManager } from './geocache-listing-tools-manager';
import {
    GeoAppChatAgent,
    GeoAppChatAgentContribution,
    GeoAppChatFastAgent,
    GeoAppChatLocalAgent,
    GeoAppChatStrongAgent,
    GeoAppChatWebAgent
} from './geoapp-chat-agent';
import { GeoAppOcrAgentContribution } from './geoapp-ocr-agent';
import { GeoAppAiScorerAgentContribution } from './geoapp-ai-scorer-agent';
import { GeoAppCodexLanguageModelsContribution } from './geoapp-codex-language-models';
import { GeoAppOpenRouterLanguageModelsContribution } from './geoapp-openrouter-language-models';
import { GeoAppTranslateDescriptionAgentContribution } from './geoapp-translate-description-agent';
import { GeoAppLogsAnalyzerAgentContribution } from './geoapp-logs-analyzer-agent';
import {
    GeoAppOutingAnalyzerAgent,
    GeoAppOutingAnalyzerAgentContribution,
} from './geoapp-outing-analyzer-agent';
import { GeoAppLogImproverAgentContribution } from './geoapp-log-improver-agent';
import { GeoAppLogTranslatorAgentContribution } from './geoapp-log-translator-agent';
import { GeoAppChatBridge } from './geoapp-chat-bridge';
import { GeoAppAiToolCatalog } from './geoapp-chat-tool-catalog';
import { GeoAppChatPolicyService } from './geoapp-chat-policy-service';
import { GeoAppChatPolicyWidget } from './geoapp-chat-policy-widget';
import { GeoAppChatSkillSeeder } from './geoapp-chat-skill-seeder';
import { GeoAppChatSkillStateService } from './geoapp-chat-skill-state-service';
import { GeoAppChatConfigurationService } from './geoapp-chat-configuration-service';
import { GeoAppAiModelResolutionService } from './geoapp-ai-model-resolution-service';
import { GeoAppAiSetupService } from './geoapp-ai-setup-service';
import { GeoAppAiSetupWidget } from './geoapp-ai-setup-widget';
import { GeoAppAiSetupReminderContribution } from './geoapp-ai-setup-reminder-contribution';
import { GeoAppAiExecutionHistoryStore, GeoAppAiExecutionService } from './geoapp-ai-execution-service';
import { TheiaGeoAppAiExecutionHistoryStore } from './geoapp-ai-execution-history-store';
import { GeoAppAiOperationRecorder } from '@mysterai/theia-plugins/lib/common/ai-model-contract';
import { ChatAgent } from '@theia/ai-chat/lib/common/chat-agents';
import { GeocachingAuthWidget } from './geocaching-auth-widget';
import { GeocachingFriendsWidget } from './geocaching-friends-widget';
import { GeocachingFriendSummaryWidget } from './geocaching-friend-summary-widget';
import { ArchiveManagerWidget } from './archive-manager-widget';
import { TrackablesWidget } from './trackables-widget';
import { GpsVisitsWidget } from './gps-visits-widget';
import { GpsVisitsService } from './gps-visits-service';
import { TrackablesService } from './trackables-service';
import { GeocacheImagesService } from './geocache-images-service';
import { ZonesMenuContribution } from './zones-menu-contribution';
import { GeoAppSidebarContribution } from './geoapp-sidebar-contribution';
import { GeoAppSidebarDefaultsContribution } from './sidebar/geoapp-sidebar-defaults-contribution';
import { MapManagerViewContribution } from './map/map-manager-view-contribution';
import { GeoAppSidebarController } from './sidebar/geoapp-sidebar-controller';
import {
    GeoAppSidebarCustomizationDialog,
    GeoAppSidebarCustomizationDialogProps,
} from './sidebar/geoapp-sidebar-customization-dialog';
import { GeoAppSidebarCustomizationContribution } from './sidebar/geoapp-sidebar-customization-contribution';
import '../../src/browser/style/geoapp-sidebar-customization.css';
import { LayoutAutoSaveContribution } from './layout-auto-save-contribution';
import { ServerLogTerminalWidget } from './server-log-terminal-widget';
import { BackendApiClient } from './backend-api-client';
import { ZonesService } from './zones-service';
import { GeocachesService } from './geocaches-service';
import { FriendsService } from './friends-service';
import { ImportAroundService } from './import-around-service';
import { OutingAnalysisController } from './outing-analysis-controller';
import { OutingPlanCaptureService } from './outing-plan-capture';
import { OutingPlanResponseObserver } from './outing-plan-response-observer';
import { OutingPlanService } from './outing-plan-service';
import { OutingPlanToolsManager } from './outing-plan-tools-manager';
import { OutingPlanWidget } from './outing-plan-widget';
import { OutingPlanNotificationContribution } from './outing-plan-notification-contribution';
import { GeoAppChatResponseObserver } from './geoapp-chat-shared';
import { GeoAppWidgetEventsService } from './geoapp-widget-events-service';
import { GeocacheDetailsService } from './geocache-details-service';
import { GeocacheDetailsArchiveController } from './geocache-details-archive-controller';
import { GeocacheDetailsChatController } from './geocache-details-chat-controller';
import { GeocacheDetailsNavigationController } from './geocache-details-navigation-controller';
import { GeocacheDetailsNotesController } from './geocache-details-notes-controller';
import { GeocacheDetailsPreferencesController } from './geocache-details-preferences-controller';
import { GeocacheDetailsContentController } from './geocache-details-content-controller';
import { GeocacheDetailsTranslationController } from './geocache-details-translation-controller';
import { GeocacheNotesService } from './geocache-notes-service';
import { GeocacheNotesController } from './geocache-notes-controller';
import { ArchiveManagerService } from './archive-manager-service';
import { ArchiveManagerController } from './archive-manager-controller';
import {
    GeocacheDetailsHeaderActionContribution,
    GeocacheDetailsHeaderActionRegistry
} from './geocache-details-header-actions';
export default new ContainerModule(bind => {
    bindRootContributionProvider(bind, GeocacheDetailsHeaderActionContribution);

    bind(BackendApiClient).toSelf().inSingletonScope();
    bind(ZonesService).toSelf().inSingletonScope();
    bind(GeocachesService).toSelf().inSingletonScope();
    bind(GpsVisitsService).toSelf().inSingletonScope();
    bind(TrackablesService).toSelf().inSingletonScope();
    bind(GeocacheImagesService).toSelf().inSingletonScope();
    bind(FriendsService).toSelf().inSingletonScope();
    bind(ImportAroundService).toSelf().inSingletonScope();
    bind(OutingAnalysisController).toSelf().inSingletonScope();
    bind(OutingPlanService).toSelf().inSingletonScope();
    bind(OutingPlanCaptureService).toSelf().inSingletonScope();
    bind(GeocacheDetailsService).toSelf().inSingletonScope();
    bind(GeocacheDetailsTracker).toSelf().inSingletonScope();
    bind(GeocacheLogsFetchService).toSelf().inSingletonScope();
    bind(GeocacheLogsAnalysisService).toSelf().inSingletonScope();
    bind(GeocacheLogImagesService).toSelf().inSingletonScope();
    bind(GeocacheNotesService).toSelf().inSingletonScope();
    bind(ArchiveManagerService).toSelf().inSingletonScope();
    bind(GeocacheDetailsArchiveController).toSelf().inSingletonScope();
    bind(GeocacheDetailsChatController).toSelf().inSingletonScope();
    bind(GeocacheDetailsContentController).toSelf().inSingletonScope();
    bind(GeocacheDetailsNavigationController).toSelf().inSingletonScope();
    bind(GeocacheDetailsNotesController).toSelf().inSingletonScope();
    bind(GeocacheDetailsPreferencesController).toSelf().inSingletonScope();
    bind(GeocacheDetailsTranslationController).toSelf().inSingletonScope();
    bind(GeocacheDetailsHeaderActionRegistry).toSelf().inSingletonScope();
    bind(GeocacheNotesController).toSelf().inSingletonScope();
    bind(ArchiveManagerController).toSelf().inSingletonScope();
    bind(GeoAppWidgetEventsService).toSelf().inSingletonScope();

    bind(ZonesTreeWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: ZonesTreeWidget.ID,
        createWidget: () => ctx.container.get(ZonesTreeWidget)
    })).inSingletonScope();

    bind(ActivityWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: ActivityWidget.ID,
        createWidget: () => ctx.container.get(ActivityWidget)
    })).inSingletonScope();

    bind(ActivityContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(ActivityContribution);
    bind(CommandContribution).toService(ActivityContribution);

    // ZoneGeocachesWidget: instances gérées par ZoneTabsManager et le WidgetManager (plusieurs onglets possibles)
    bind(ZoneGeocachesWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: ZoneGeocachesWidget.ID,
        createWidget: (options?: any) => {
            const widget = ctx.container.get(ZoneGeocachesWidget);
            if (options?.instanceId) {
                widget.id = `${ZoneGeocachesWidget.ID}#${options.instanceId}`;
            }
            return widget;
        }
    })).inSingletonScope();

    // GeocacheDetailsWidget: instances gérées par GeocacheTabsManager et le WidgetManager (plusieurs onglets possibles)
    bind(GeocacheDetailsWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: GeocacheDetailsWidget.ID,
        createWidget: (options?: any) => {
            const widget = ctx.container.get(GeocacheDetailsWidget);
            if (options?.instanceId) {
                widget.id = `${GeocacheDetailsWidget.ID}#${options.instanceId}`;
            }
            return widget;
        }
    })).inSingletonScope();

    // GeocacheImageEditorWidget: instances gérées par GeocacheImageEditorTabsManager (plusieurs onglets possibles)
    bind(GeocacheImageEditorWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: GeocacheImageEditorWidget.ID,
        createWidget: (options?: any) => {
            const widget = ctx.container.get(GeocacheImageEditorWidget);
            if (options?.instanceId) {
                widget.id = `${GeocacheImageEditorWidget.ID}#${options.instanceId}`;
            }
            return widget;
        }
    })).inSingletonScope();

    // Widget des logs de géocache (affichable dans right, bottom ou main)
    bind(GeocacheLogsWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: GeocacheLogsWidget.ID,
        createWidget: () => ctx.container.get(GeocacheLogsWidget)
    })).inSingletonScope();

    bind(GeocacheLogEditorWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: GeocacheLogEditorWidget.ID,
        createWidget: (options?: any) => {
            const widget = ctx.container.get(GeocacheLogEditorWidget);
            if (options?.instanceId) {
                widget.id = `${GeocacheLogEditorWidget.ID}#${options.instanceId}`;
            }
            return widget;
        }
    })).inSingletonScope();

    // Widget des notes de géocache (affichable dans right, bottom ou main)
    bind(GeocacheNotesWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: GeocacheNotesWidget.ID,
        createWidget: () => ctx.container.get(GeocacheNotesWidget)
    })).inSingletonScope();

    bind(MapService).toSelf().inSingletonScope();
    
    // MapWidget n'est plus singleton pour permettre plusieurs instances
    bind(MapWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: MapWidget.ID,
        createWidget: () => {
            // Créer un child container pour chaque widget
            const child = ctx.container.createChild();
            return child.get(MapWidget);
        }
    })).inSingletonScope();
    
    // MapWidgetFactory avec configuration du créateur
    bind(MapWidgetFactory).toSelf().inSingletonScope().onActivation((context, factory) => {
        // Configurer le créateur de widget avec accès au container
        factory.setWidgetCreator((mapContext) => {
            const child = context.container.createChild();
            const widget = child.get(MapWidget);
            if (mapContext) {
                widget.setContext(mapContext);
            }
            return widget;
        });
        return factory;
    });

    bind(MapManagerWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: MapManagerWidget.ID,
        createWidget: () => ctx.container.get(MapManagerWidget)
    })).inSingletonScope();

    // Gestionnaire centralisé des onglets de détails de géocaches
    bind(GeocacheTabsManager).toSelf().inSingletonScope();

    bind(GeocacheLogEditorTabsManager).toSelf().inSingletonScope();

    // Gestionnaire centralisé des onglets d'éditeur d'images
    bind(GeocacheImageEditorTabsManager).toSelf().inSingletonScope();

    bind(GeocacheImageEditorFrontendContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeocacheImageEditorFrontendContribution);

    // Atelier stégano : un onglet par image (le WidgetManager réutilise celui de la même image).
    bind(GeocacheStegWorkshopWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: GeocacheStegWorkshopWidget.ID,
        createWidget: (options?: { imageId?: number }) => {
            const widget = ctx.container.get(GeocacheStegWorkshopWidget);
            widget.id = `${GeocacheStegWorkshopWidget.ID}#${options?.imageId ?? 0}`;
            return widget;
        }
    })).inSingletonScope();
    bind(GeocacheStegWorkshopContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeocacheStegWorkshopContribution);

    // Gestionnaire centralisé des onglets de tableaux de géocaches par zone
    bind(ZoneTabsManager).toSelf().inSingletonScope();

    bind(ZonesFrontendContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(ZonesFrontendContribution);
    bind(FrontendApplicationContribution).toService(PendingCoordinatePushStartupContribution);

    bind(NoteImageUrlContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(NoteImageUrlContribution);

    bind(ZonesCommandContribution).toSelf().inSingletonScope();
    bind(CommandContribution).toService(ZonesCommandContribution);
    bind(FrontendApplicationContribution).toService(ZonesCommandContribution);

    // Contribution pour les menus
    bind(ZonesMenuContribution).toSelf().inSingletonScope();
    bind(MenuContribution).toService(ZonesMenuContribution);

    // Contribution pour la sidebar (icônes en bas de la barre latérale)
    bind(GeoAppSidebarContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeoAppSidebarContribution);
    bind(MenuContribution).toService(GeoAppSidebarContribution);

    // Vues latérales par défaut : créées dans `initializeLayout` uniquement
    // (jamais après une restauration), depuis le registre geoapp-sidebar-views.
    bind(GeoAppSidebarDefaultsContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeoAppSidebarDefaultsContribution);
    // Vue « Cartes » homogénéisée (AbstractViewContribution + toggle command).
    bindViewContribution(bind, MapManagerViewContribution);

    // Dialogue « Personnaliser les barres latérales » : contrôleur singleton
    // (façade du registre), dialog réutilisable (AbstractDialog détache sans
    // disposer), commandes geoapp.sidebar.customize / geoapp.sidebar.reset.
    bind(GeoAppSidebarController).toSelf().inSingletonScope();
    bind(GeoAppSidebarCustomizationDialogProps).toConstantValue({
        title: 'Personnaliser les barres latérales',
    });
    bind(GeoAppSidebarCustomizationDialog).toSelf().inSingletonScope();
    bind(GeoAppSidebarCustomizationContribution).toSelf().inSingletonScope();
    bind(CommandContribution).toService(GeoAppSidebarCustomizationContribution);
    bind(MenuContribution).toService(GeoAppSidebarCustomizationContribution);

    bind(LayoutAutoSaveContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(LayoutAutoSaveContribution);

    bind(CheckerToolsManager).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(CheckerToolsManager);

    bind(FoundCoordinatesToolsManager).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(FoundCoordinatesToolsManager);

    bind(GeocacheListingToolsManager).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeocacheListingToolsManager);

    // Capture du rapport de sortie : le tool est la voie normale, l'observateur de
    // reponse le filet qui repeche le bloc JSON et attache le texte redige.
    bind(OutingPlanToolsManager).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(OutingPlanToolsManager);
    bind(OutingPlanResponseObserver).toSelf().inSingletonScope();
    bind(GeoAppChatResponseObserver).toService(OutingPlanResponseObserver);
    bind(OutingPlanNotificationContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(OutingPlanNotificationContribution);

    bind(GeoAppOcrAgentContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeoAppOcrAgentContribution);

    bind(GeoAppAiScorerAgentContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeoAppAiScorerAgentContribution);

    bind(GeoAppCodexLanguageModelsContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeoAppCodexLanguageModelsContribution);

    bind(GeoAppOpenRouterLanguageModelsContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeoAppOpenRouterLanguageModelsContribution);

    bind(GeoAppTranslateDescriptionAgentContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeoAppTranslateDescriptionAgentContribution);

    bind(GeoAppLogsAnalyzerAgentContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeoAppLogsAnalyzerAgentContribution);

    bind(GeoAppLogImproverAgentContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeoAppLogImproverAgentContribution);

    bind(GeoAppLogTranslatorAgentContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeoAppLogTranslatorAgentContribution);

    bind(GeoAppChatBridge).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeoAppChatBridge);

    bind(GeoAppAiToolCatalog).toSelf().inSingletonScope();
    bind(GeoAppChatPolicyService).toSelf().inSingletonScope();
    bind(GeoAppChatConfigurationService).toSelf().inSingletonScope();
    bind(GeoAppAiModelResolutionService).toSelf().inSingletonScope();
    bind(GeoAppAiSetupService).toSelf().inSingletonScope();
    bind(GeoAppAiExecutionHistoryStore).to(TheiaGeoAppAiExecutionHistoryStore).inSingletonScope();
    bind(GeoAppAiExecutionService).toSelf().inSingletonScope();
    bind(GeoAppAiOperationRecorder).toService(GeoAppAiExecutionService);

    bind(OutingPlanWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: OutingPlanWidget.ID,
        createWidget: () => ctx.container.get(OutingPlanWidget)
    })).inSingletonScope();

    bind(GeoAppChatPolicyWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: GeoAppChatPolicyWidget.ID,
        createWidget: () => ctx.container.get(GeoAppChatPolicyWidget)
    })).inSingletonScope();

    bind(GeoAppAiSetupWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: GeoAppAiSetupWidget.ID,
        createWidget: () => ctx.container.get(GeoAppAiSetupWidget)
    })).inSingletonScope();
    bind(GeoAppAiSetupReminderContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeoAppAiSetupReminderContribution);

    bind(GeoAppChatSkillSeeder).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeoAppChatSkillSeeder);
    bind(GeoAppChatSkillStateService).toSelf().inSingletonScope();

    bind(GeoAppChatAgentContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeoAppChatAgentContribution);

    bind(GeoAppChatAgent).toSelf().inSingletonScope();
    bind(ChatAgent).toService(GeoAppChatAgent);

    bind(GeoAppChatLocalAgent).toSelf().inSingletonScope();
    bind(ChatAgent).toService(GeoAppChatLocalAgent);

    bind(GeoAppChatFastAgent).toSelf().inSingletonScope();
    bind(ChatAgent).toService(GeoAppChatFastAgent);

    bind(GeoAppChatStrongAgent).toSelf().inSingletonScope();
    bind(ChatAgent).toService(GeoAppChatStrongAgent);

    bind(GeoAppChatWebAgent).toSelf().inSingletonScope();
    bind(ChatAgent).toService(GeoAppChatWebAgent);

    // Analyse de sortie : agent chat à part entière, avec son propre prompt système et
    // son propre modèle assignable dans les réglages IA de Theia.
    bind(GeoAppOutingAnalyzerAgent).toSelf().inSingletonScope();
    bind(ChatAgent).toService(GeoAppOutingAnalyzerAgent);
    bind(GeoAppOutingAnalyzerAgentContribution).toSelf().inSingletonScope();
    bind(FrontendApplicationContribution).toService(GeoAppOutingAnalyzerAgentContribution);

    // Widget d'authentification Geocaching.com
    bind(GeocachingAuthWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: GeocachingAuthWidget.ID,
        createWidget: () => ctx.container.get(GeocachingAuthWidget)
    })).inSingletonScope();

    // Widget Amis Geocaching.com (liste, activité, à faire)
    bind(GeocachingFriendsWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: GeocachingFriendsWidget.ID,
        createWidget: () => ctx.container.get(GeocachingFriendsWidget)
    })).inSingletonScope();

    // Widget de la fiche synthétique d'un ami
    bind(GeocachingFriendSummaryWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: GeocachingFriendSummaryWidget.ID,
        createWidget: () => ctx.container.get(GeocachingFriendSummaryWidget)
    })).inSingletonScope();

    // Widget Trackables (lot 5) : inventaire, log autonome, fiche.
    // Les widgets liés à un WidgetFactory ne sont PAS en singleton : fermer un
    // widget le dispose (`onCloseRequest` → `dispose()`), et récupérer la même
    // instance disposée au prochain `getOrCreateWidget` affichait un onglet
    // noir sans contenu. Le WidgetManager dédoublonne déjà tant que le widget
    // existe — le « singleton » est assuré par lui, pas par le scope Inversify.
    bind(TrackablesWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: TrackablesWidget.ID,
        createWidget: () => ctx.container.get(TrackablesWidget)
    })).inSingletonScope();

    // Widget Visites GPS (documentation/garmin-visites-technique.md) : pas de
    // singleton Inversify, pour la même raison que Trackables ci-dessus.
    bind(GpsVisitsWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: GpsVisitsWidget.ID,
        createWidget: () => ctx.container.get(GpsVisitsWidget)
    })).inSingletonScope();

    // Widget de gestion de l'archive de résolution
    bind(ArchiveManagerWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: ArchiveManagerWidget.ID,
        createWidget: () => ctx.container.get(ArchiveManagerWidget)
    })).inSingletonScope();

    bind(ServerLogTerminalWidget).toSelf();
    bind(WidgetFactory).toDynamicValue(ctx => ({
        id: ServerLogTerminalWidget.ID,
        createWidget: () => ctx.container.get(ServerLogTerminalWidget)
    })).inSingletonScope();
});
