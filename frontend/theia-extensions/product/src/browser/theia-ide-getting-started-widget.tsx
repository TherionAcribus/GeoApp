/********************************************************************************
 * Copyright (C) 2020 EclipseSource and others.
 *
 * This program and the accompanying materials are made available under the
 * terms of the MIT License, which is available in the project root.
 *
 * SPDX-License-Identifier: MIT
 ********************************************************************************/

import * as React from 'react';

import { Message } from '@theia/core/lib/browser';
import { CommandService, PreferenceService } from '@theia/core/lib/common';
import { inject, injectable, optional } from '@theia/core/shared/inversify';
import { GettingStartedWidget } from '@theia/getting-started/lib/browser/getting-started-widget';
import { Button } from 'geoapp-ui';
import { BackendApiClient } from 'theia-ide-zones-ext/lib/browser/backend-api-client';
import { ZonesService } from 'theia-ide-zones-ext/lib/browser/zones-service';
import { GeoAppWidgetEventsService } from 'theia-ide-zones-ext/lib/browser/geoapp-widget-events-service';
import { ZoneTabsManager } from 'theia-ide-zones-ext/lib/browser/zone-tabs-manager';
import { GeocacheTabsManager } from 'theia-ide-zones-ext/lib/browser/geocache-tabs-manager';
import { OutingPlanService } from 'theia-ide-zones-ext/lib/browser/outing-plan-service';
import { GeoAppAiSetupService, GeoAppAiSetupStatus } from 'theia-ide-zones-ext/lib/browser/geoapp-ai-setup-service';
import { WelcomeDashboard } from './welcome-dashboard';

const AI_SETUP_COMMAND_ID = 'geoapp.ai.setup.open';

@injectable()
export class TheiaIDEGettingStartedWidget extends GettingStartedWidget {

    @inject(CommandService)
    protected readonly commandService: CommandService;

    @inject(PreferenceService)
    protected readonly preferenceService: PreferenceService;

    @inject(BackendApiClient)
    protected readonly apiClient: BackendApiClient;

    @inject(ZonesService)
    protected readonly zonesService: ZonesService;

    @inject(GeoAppWidgetEventsService)
    protected readonly widgetEventsService: GeoAppWidgetEventsService;

    @inject(ZoneTabsManager)
    protected readonly zoneTabsManager: ZoneTabsManager;

    @inject(GeocacheTabsManager)
    protected readonly geocacheTabsManager: GeocacheTabsManager;

    @inject(OutingPlanService)
    protected readonly outingPlanService: OutingPlanService;

    @inject(GeoAppAiSetupService) @optional()
    protected readonly aiSetupService: GeoAppAiSetupService | undefined;

    /** Indéfini tant que les fournisseurs n'ont pas fini d'enregistrer leurs modèles. */
    protected aiSetupStatus: GeoAppAiSetupStatus | undefined;
    /** « Plus tard » : masque le bandeau jusqu'au prochain démarrage. */
    protected aiSetupPostponed = false;

    /** Incrémenté à chaque affichage : le tableau de bord recharge ses données. */
    protected dashboardRevision = 0;

    protected async doInit(): Promise<void> {
        await super.doInit();
        await this.preferenceService.ready;
        // Backend changé : le tableau de bord est remonté (key sur la base URL)
        // pour recharger listes et historiques du nouveau serveur.
        this.toDispose.push(this.preferenceService.onPreferenceChanged(change => {
            if (change.preferenceName === 'geoApp.backend.apiBaseUrl') {
                this.update();
            }
        }));
        this.update();
        this.watchAiSetup();
    }

    protected watchAiSetup(): void {
        const service = this.aiSetupService;
        if (!service) {
            return;
        }
        // Avant whenSettled, « non prête » serait un faux positif : le bandeau clignoterait.
        service.whenSettled.then(async () => {
            this.toDispose.push(service.onDidChangeStatus(status => {
                this.aiSetupStatus = status;
                this.update();
            }));
            this.aiSetupStatus = await service.getStatus();
            this.update();
        }).catch(error => console.debug('[GeoAppWelcome] état de l\'IA indisponible', error));
    }

    protected onActivateRequest(msg: Message): void {
        super.onActivateRequest(msg);
        // Focus sur la première action principale (recherche globale).
        const primary = this.node.querySelector<HTMLElement>('.geoapp-welcome-search');
        if (primary) {
            primary.focus();
        }
    }

    protected onAfterShow(msg: Message): void {
        super.onAfterShow(msg);
        // Recharger les listes quand on revient sur l'accueil.
        this.dashboardRevision++;
        this.update();
    }

    protected render(): React.ReactNode {
        return (
            <div className='geoapp-welcome'>
                <div className='geoapp-welcome-hero'>
                    <div className='geoapp-welcome-logo' />
                    <div className='geoapp-welcome-hero-text'>
                        <h1 className='geoapp-welcome-app-name'>GeoApp</h1>
                        <p className='geoapp-welcome-subtitle'>Tableau de bord</p>
                    </div>
                    <svg className='geoapp-welcome-topo' viewBox='0 0 320 90' aria-hidden='true' focusable='false'>
                        <path d='M10 70 C 70 20, 120 95, 190 45 S 300 10, 315 60' />
                        <path d='M25 80 C 85 35, 135 100, 200 55 S 305 25, 320 72' />
                        <path d='M5 58 C 60 12, 115 82, 180 38 S 295 5, 308 50' />
                        <path d='M40 88 C 95 48, 150 105, 215 65 S 310 40, 322 82' />
                    </svg>
                </div>

                <WelcomeDashboard
                    key={this.apiClient.getBaseUrl()}
                    api={this.apiClient}
                    zones={this.zonesService}
                    events={this.widgetEventsService}
                    zoneTabs={this.zoneTabsManager}
                    cacheTabs={this.geocacheTabsManager}
                    plans={this.outingPlanService}
                    commands={this.commandService}
                    revision={this.dashboardRevision}
                />

                {this.renderAiSetup() ?? this.renderAiSetupLink()}

                <div className='gs-preference-container'>
                    {this.renderPreferences()}
                </div>
            </div>
        );
    }

    protected renderAiSetup(): React.ReactNode {
        const status = this.aiSetupStatus;
        if (!status || !status.aiEnabled) {
            return undefined;
        }
        const openSetup = (): void => { this.commandService.executeCommand(AI_SETUP_COMMAND_ID); };
        if (status.ready) {
            return (
                <div className='geoapp-welcome-ai-ready'>
                    <span className='codicon codicon-pass-filled' />
                    <span>IA prête{status.defaultModelLabel ? ` · ${status.defaultModelLabel}` : ''}</span>
                    <a href='#' onClick={event => { event.preventDefault(); openSetup(); }}>Modifier</a>
                </div>
            );
        }
        if (status.dismissed || this.aiSetupPostponed) {
            return undefined;
        }
        return (
            <div className='geoapp-welcome-ai-banner'>
                <span className='codicon codicon-sparkle' />
                <div className='geoapp-welcome-ai-banner-text'>
                    <strong>L'IA n'est pas encore configurée.</strong>
                    <span>Deux minutes suffisent pour activer l'assistant @Aide et les analyses.</span>
                </div>
                <div className='geoapp-welcome-ai-banner-actions'>
                    <Button variant='primary' onClick={openSetup}>Configurer l'IA</Button>
                    <Button variant='secondary' onClick={() => { this.aiSetupPostponed = true; this.update(); }}>Plus tard</Button>
                    <Button
                        variant='secondary'
                        onClick={() => { void this.aiSetupService?.setDismissed(true); this.aiSetupPostponed = true; this.update(); }}
                    >
                        Ne plus proposer
                    </Button>
                </div>
            </div>
        );
    }

    /** Lien discret quand ni le statut « prête » ni le bandeau ne proposent déjà un accès. */
    protected renderAiSetupLink(): React.ReactNode {
        return (
            <button
                className='geoapp-welcome-ai-setup-link'
                onClick={() => { this.commandService.executeCommand(AI_SETUP_COMMAND_ID); }}
            >
                <span className='codicon codicon-sparkle' />
                <span>Configurer l'IA</span>
            </button>
        );
    }
}
