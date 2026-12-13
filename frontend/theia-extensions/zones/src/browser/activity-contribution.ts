import { inject, injectable } from '@theia/core/shared/inversify';
import { CommandContribution, CommandRegistry } from '@theia/core/lib/common';
import { ApplicationShell, FrontendApplicationContribution, WidgetManager } from '@theia/core/lib/browser';
import { DisposableCollection } from '@theia/core/lib/common/disposable';
import { StatusBar, StatusBarAlignment } from '@theia/core/lib/browser/status-bar/status-bar';
import { PreferenceService } from '@theia/core/lib/common';
import { ActivityHandle, activities } from './activity-store';
import { ActivityWidget } from './activity-widget';
import { ZoneGeocachesWidget } from './zone-geocaches-widget';
import { BackendApiClient } from './backend-api-client';
import { MapWidget } from './map/map-widget';

export const ACTIVITY_COMMANDS = {
    OPEN: 'geoapp.tasks.open',
    PROBE: 'geoapp.tasks.probe',
} as const;

const ZONE_STATUS_ID = 'geoapp-zone-status';
const ACTIVITY_STATUS_ID = 'geoapp-activity-status';
const BACKEND_STATUS_ID = 'geoapp-backend-status';

interface BatchActivityDetail {
    taskId: string;
    status: string;
    percentage?: number;
    paused?: boolean;
    failed?: number;
    total?: number;
}

/** Barre d'état métier : zone visible, tâches, joignabilité du serveur. */
@injectable()
export class ActivityContribution implements FrontendApplicationContribution, CommandContribution {
    @inject(StatusBar) protected readonly statusBar!: StatusBar;
    @inject(ApplicationShell) protected readonly shell!: ApplicationShell;
    @inject(BackendApiClient) protected readonly api!: BackendApiClient;
    @inject(WidgetManager) protected readonly widgetManager!: WidgetManager;
    @inject(PreferenceService) protected readonly preferences!: PreferenceService;

    private readonly batchHandles = new Map<string, ActivityHandle>();
    private zoneStatusRaf: number | undefined;
    private activityStatusRaf: number | undefined;
    private stopped = false;
    private narrow = false;

    private readonly disposables = new DisposableCollection();

    onStart(): void {
        this.disposables.push(activities.onChange(() => this.scheduleActivityStatus()));
        this.updateActivityStatus();

        window.addEventListener('geoapp-zone-status-changed', this.scheduleZoneStatus);
        window.addEventListener('geoapp-batch-activity', this.onBatchActivity as EventListener);
        window.addEventListener('resize', this.onResize);
        this.onResize();

        this.disposables.push(this.shell.onDidChangeCurrentWidget(() => this.scheduleZoneStatus()));
        this.disposables.push(this.shell.onDidRemoveWidget(() => this.scheduleZoneStatus()));
        this.scheduleZoneStatus();

        // Sonde initiale une fois les préférences chargées (URL du backend lue).
        this.preferences.ready.then(() => {
            void this.probeBackend();
            this.disposables.push(this.preferences.onPreferenceChanged(e => {
                if (e.preferenceName === 'geoApp.backend.apiBaseUrl') {
                    void this.probeBackend();
                }
            }));
        }).catch(() => { /* préférences indisponibles : la sonde reste manuelle */ });
        this.disposables.push(this.api.onDidChangeConnectivity(() => this.updateBackendStatus(false)));
    }

    onStop(): void {
        this.stopped = true;
        if (this.zoneStatusRaf !== undefined) {
            window.cancelAnimationFrame(this.zoneStatusRaf);
            this.zoneStatusRaf = undefined;
        }
        if (this.activityStatusRaf !== undefined) {
            window.cancelAnimationFrame(this.activityStatusRaf);
            this.activityStatusRaf = undefined;
        }
        this.batchHandles.clear();
        window.removeEventListener('geoapp-zone-status-changed', this.scheduleZoneStatus);
        window.removeEventListener('geoapp-batch-activity', this.onBatchActivity as EventListener);
        window.removeEventListener('resize', this.onResize);
        this.disposables.dispose();
    }

    registerCommands(registry: CommandRegistry): void {
        registry.registerCommand({ id: ACTIVITY_COMMANDS.OPEN, label: 'GeoApp : Centre de tâches' }, {
            execute: async () => {
                const widget = await this.widgetManager.getOrCreateWidget<ActivityWidget>(ActivityWidget.ID);
                if (!widget.isAttached) {
                    this.shell.addWidget(widget, { area: 'right' });
                }
                this.shell.activateWidget(widget.id);
            },
        });
        registry.registerCommand({ id: ACTIVITY_COMMANDS.PROBE, label: 'GeoApp : Tester la connexion au serveur' }, {
            execute: () => void this.probeBackend(),
        });
    }

    /* ---------------- Backend ---------------- */

    private probing = false;
    private probeQueued = false;
    private probed = false;

    private async probeBackend(): Promise<void> {
        if (this.probing) {
            // Une sonde est en vol : en re-chaîner une ensuite (ex. changement d'URL).
            this.probeQueued = true;
            return;
        }
        this.probing = true;
        this.updateBackendStatus(true);
        try {
            await this.api.probeBackend();
        } finally {
            this.probing = false;
            this.probed = true;
            this.updateBackendStatus(false);
            if (this.probeQueued && !this.stopped) {
                this.probeQueued = false;
                void this.probeBackend();
            }
        }
    }

    private updateBackendStatus(checking: boolean): void {
        const reachable = this.api.isBackendReachable();
        const text = checking
            ? '$(sync~spin) Vérification…'
            : !this.probed
                ? '$(plug) Serveur'
                : reachable
                    ? (this.narrow ? '$(plug)' : '$(plug) Serveur connecté')
                    : (this.narrow ? '$(debug-disconnect)' : '$(debug-disconnect) Hors ligne');
        void this.statusBar.setElement(BACKEND_STATUS_ID, {
            alignment: StatusBarAlignment.RIGHT,
            priority: 80,
            text,
            tooltip: this.probed
                ? `Serveur GeoApp : ${reachable ? 'connecté' : 'hors ligne'} — cliquer pour retester`
                : 'Tester la connexion au serveur GeoApp',
            command: ACTIVITY_COMMANDS.PROBE,
            className: 'geoapp-status-geoapp-backend-status',
            accessibilityInformation: {
                label: `Serveur GeoApp : ${this.probed ? (reachable ? 'connecté' : 'hors ligne') : 'non testé'} — activer pour retester`,
                role: 'button'
            },
        });
    }

    /* ---------------- Tâches ---------------- */

    private scheduleActivityStatus(): void {
        if (this.stopped || this.activityStatusRaf !== undefined) {
            return;
        }
        this.activityStatusRaf = window.requestAnimationFrame(() => {
            this.activityStatusRaf = undefined;
            this.updateActivityStatus();
        });
    }

    private updateActivityStatus(): void {
        const entries = activities.entries;
        const running = entries.filter(a => a.status === 'running');
        const attention = entries.filter(a => a.status === 'warning' || a.status === 'error').length;
        let text: string;
        let tooltip = 'Centre de tâches GeoApp';
        if (running.length > 0) {
            const first = running[0];
            const pct = first.progress !== undefined ? ` ${Math.round(first.progress)} %` : '';
            const more = running.length > 1 ? ` +${running.length - 1}` : '';
            text = this.narrow ? `$(sync~spin)${more || ''}` : `$(sync~spin) ${first.title}${pct}${more}`;
            tooltip = `${first.title} — ${first.detail ?? 'en cours'}`;
        } else {
            text = this.narrow ? '$(checklist)' : '$(checklist) Tâches';
            if (attention > 0) {
                text += ` ${attention}`;
                tooltip = `${attention} tâche${attention > 1 ? 's' : ''} à vérifier`;
            }
        }
        void this.statusBar.setElement(ACTIVITY_STATUS_ID, {
            alignment: StatusBarAlignment.LEFT,
            priority: 80,
            text,
            tooltip,
            command: ACTIVITY_COMMANDS.OPEN,
            className: 'geoapp-status-geoapp-activity-status',
            accessibilityInformation: {
                label: `Tâches GeoApp : ${tooltip} — activer pour ouvrir le panneau`,
                role: 'button'
            },
        });
    }

    private readonly onBatchActivity = (event: Event): void => {
        const detail = (event as CustomEvent<BatchActivityDetail>).detail;
        if (!detail?.taskId) {
            return;
        }
        const existing = this.batchHandles.get(detail.taskId);
        switch (detail.status) {
            case 'running':
            case 'pending': {
                if (!existing) {
                    const handle = activities.start('Plugin par lots', detail.total !== undefined ? `${detail.total} géocaches` : undefined);
                    this.batchHandles.set(detail.taskId, handle);
                    if (detail.percentage !== undefined) {
                        handle.report(detail.percentage);
                    }
                } else {
                    existing.report(detail.percentage, detail.paused ? 'En pause' : undefined);
                }
                break;
            }
            case 'completed':
                if (existing) {
                    const failed = detail.failed ?? 0;
                    existing.finish(failed > 0 ? 'warning' : 'success', failed > 0 ? `Lot terminé · ${failed} en échec` : 'Lot terminé');
                }
                this.batchHandles.delete(detail.taskId);
                break;
            case 'cancelled': existing?.finish('cancelled', 'Lot annulé'); this.batchHandles.delete(detail.taskId); break;
            case 'failed':
                existing?.finish('error', detail.failed ? `Lot en erreur · ${detail.failed} en échec` : 'Lot en erreur');
                this.batchHandles.delete(detail.taskId);
                break;
            case 'lost':
                // Un « perdu » sans tâche connue est ignoré (jamais une fausse annulation).
                if (existing) {
                    existing.finish('warning', 'Suivi interrompu');
                    this.batchHandles.delete(detail.taskId);
                }
                break;
            default:
                existing?.report(detail.percentage, detail.paused ? 'En pause' : undefined);
        }
    };

    /* ---------------- Zone ---------------- */

    private readonly scheduleZoneStatus = (): void => {
        if (this.stopped || this.zoneStatusRaf !== undefined) {
            return;
        }
        this.zoneStatusRaf = window.requestAnimationFrame(() => {
            this.zoneStatusRaf = undefined;
            this.updateZoneStatus();
        });
    };

    private findVisibleZoneWidget(): ZoneGeocachesWidget | undefined {
        const current = this.shell.currentWidget;
        if (current instanceof ZoneGeocachesWidget) {
            return current;
        }
        // Carte de zone active (dock bas) : son contexte donne la zone.
        if (current instanceof MapWidget) {
            const zoneId = current.getContext?.().zoneId;
            if (zoneId !== undefined) {
                const w = this.shell.getWidgets('main').find(x => x instanceof ZoneGeocachesWidget && (x as ZoneGeocachesWidget).getZoneStatus()?.id === zoneId);
                if (w) {
                    return w as ZoneGeocachesWidget;
                }
            }
        }
        // Panneau latéral/bas focalisé : dernière zone visible.
        return this.shell.getWidgets('main').find((w): w is ZoneGeocachesWidget => w instanceof ZoneGeocachesWidget && w.isVisible);
    }

    private updateZoneStatus(): void {
        const widget = this.findVisibleZoneWidget();
        const status = widget?.getZoneStatus();
        if (!status) {
            void this.statusBar.removeElement(ZONE_STATUS_ID);
            return;
        }
        const short = status.name.length > 22 ? `${status.name.slice(0, 21)}…` : status.name;
        const safe = short.replace(/\$/g, '\\$');
        const parts = [`$(layers) ${safe}`];
        if (status.count !== undefined) {
            parts.push(`${status.count} caches`);
        }
        if (status.selected > 0) {
            parts.push(`${status.selected} sélectionnée${status.selected > 1 ? 's' : ''}`);
        }
        const selectedLabel = status.selected > 0 ? `${status.selected} sél.` : '';
        void this.statusBar.setElement(ZONE_STATUS_ID, {
            alignment: StatusBarAlignment.LEFT,
            priority: 90,
            text: this.narrow ? `$(layers) ${selectedLabel || (status.count ?? '')}` : parts.join(' · '),
            tooltip: `Zone ${status.name}${status.count !== undefined ? ` — ${status.count} géocaches` : ' — chargement…'}${status.selected > 0 ? ` — ${status.selected} sélectionnée${status.selected > 1 ? 's' : ''}` : ''}`,
            command: 'zones:open',
            className: 'geoapp-status-geoapp-zone-status',
            accessibilityInformation: {
                label: `Zone ${status.name}${status.selected > 0 ? `, ${status.selected} sélectionnée${status.selected > 1 ? 's' : ''}` : ''} — activer pour ouvrir les zones`,
                role: 'button'
            },
        });
    }

    private readonly onResize = (): void => {
        const narrow = window.innerWidth < 720;
        if (narrow !== this.narrow) {
            this.narrow = narrow;
            this.updateActivityStatus();
            this.updateBackendStatus(false);
            this.scheduleZoneStatus();
        }
    };
}
