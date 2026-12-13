import * as React from 'react';
import { CommandService } from '@theia/core/lib/common';
import { Button, IconButton } from 'geoapp-ui';
import type { BackendApiClient } from 'theia-ide-zones-ext/lib/browser/backend-api-client';
import type { ZonesService, ZoneDto } from 'theia-ide-zones-ext/lib/browser/zones-service';
import type { GeoAppWidgetEventsService } from 'theia-ide-zones-ext/lib/browser/geoapp-widget-events-service';
import type { ZoneTabsManager } from 'theia-ide-zones-ext/lib/browser/zone-tabs-manager';
import type { GeocacheTabsManager } from 'theia-ide-zones-ext/lib/browser/geocache-tabs-manager';
import type { OutingPlanService } from 'theia-ide-zones-ext/lib/browser/outing-plan-service';
import type { OutingPlanRecord } from 'theia-ide-zones-ext/lib/browser/outing-plan-types';
import {
    readHistory,
    clearHistory,
    type RecentItem
} from 'theia-ide-zones-ext/lib/browser/dashboard-history';
import { useDashboardList, type SectionState } from './dashboard-list';
import { DashboardTools } from './dashboard-tools';

export interface DashboardProps {
    api: BackendApiClient;
    zones: ZonesService;
    events: GeoAppWidgetEventsService;
    zoneTabs: ZoneTabsManager;
    cacheTabs: GeocacheTabsManager;
    plans: OutingPlanService;
    commands: CommandService;
    /** Incrémenté à chaque affichage de la page : relance les chargements. */
    revision: number;
}

interface InProgressGeocache {
    id: number;
    gc_code: string;
    name: string;
    zone_name: string;
}

const GENERIC_ERROR = 'Données indisponibles. Vérifiez la connexion au serveur.';

function localToday(): string {
    const now = new Date();
    return `${now.getFullYear()}-${`${now.getMonth() + 1}`.padStart(2, '0')}-${`${now.getDate()}`.padStart(2, '0')}`;
}

const shortDateFormatter = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short' });
const timeFormatter = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });

function planDateLabel(plan: OutingPlanRecord): string {
    const parsed = new Date(`${plan.outing_date}T00:00:00`);
    return Number.isNaN(parsed.getTime()) ? plan.outing_date : shortDateFormatter.format(parsed);
}

export const WelcomeDashboard: React.FC<DashboardProps> = props => {
    const { api, zones, events, zoneTabs, cacheTabs, plans, commands, revision } = props;
    const base = api.getBaseUrl();

    // --- Sections : chargements indépendants, relance ciblée via retry ---
    const fetchInProgress = React.useCallback(
        () => api.requestJson<{ geocaches: InProgressGeocache[] }>('/api/geocaches/in-progress')
            .then(result => result.geocaches || []),
        [api]
    );
    const [inProgress, retryInProgress] = useDashboardList(fetchInProgress, revision);

    const fetchPlans = React.useCallback(() => plans.listPlans({ limit: 30 }), [plans]);
    const [planState, retryPlans] = useDashboardList(fetchPlans, revision);

    const [history, setHistory] = React.useState<RecentItem[]>(() => readHistory(base));
    const [historyFilter, setHistoryFilter] = React.useState<'all' | 'zone' | 'cache'>('all');
    const [showAllHistory, setShowAllHistory] = React.useState(false);
    const [showAllProgress, setShowAllProgress] = React.useState(false);
    const [showAllPlans, setShowAllPlans] = React.useState(false);
    const [gpxPickerOpen, setGpxPickerOpen] = React.useState(false);
    const gpxPickerId = React.useId();
    const gpxTrigger = React.useRef<HTMLButtonElement>(null);
    const closeGpxPicker = (): void => {
        setGpxPickerOpen(false);
        gpxTrigger.current?.focus({ preventScroll: true });
    };
    const focusGpxPicker = React.useCallback((node: HTMLDivElement | null) => node?.focus(), []);

    // Zones pour l'import GPX : chargées seulement quand le sélecteur est ouvert.
    const fetchGpxZones = React.useCallback(
        () => zones.list<ZoneDto>(false, false).then(items => items.filter(z => !z.is_folder)),
        [zones]
    );
    const [gpxZones, retryGpxZones] = useDashboardList(fetchGpxZones, 0, gpxPickerOpen);

    // Backend changé : l'historique suit le scope local du nouveau serveur.
    React.useEffect(() => {
        setHistory(readHistory(base));
    }, [base]);

    // Abonnements : un événement relance la liste concernée (retry), jamais de
    // refetch en boucle sur simple événement de connectivité.
    React.useEffect(() => {
        const disposables = [
            plans.onDidChangePlans(() => retryPlans()),
            events.onDidChangeGeocache(event => {
                if (event.reason === 'solved-status-updated' || event.reason === 'deleted') {
                    retryInProgress();
                }
            }),
            events.onDidChangeZoneList(() => retryGpxZones())
        ];
        const historyListener = (): void => setHistory(readHistory(base));
        window.addEventListener('geoapp-history-changed', historyListener);
        return () => {
            disposables.forEach(d => d.dispose());
            window.removeEventListener('geoapp-history-changed', historyListener);
        };
    }, [retryInProgress, retryPlans, retryGpxZones, plans, events, base]);

    // --- Filtres et découpages ---
    const filteredHistory = history
        .filter(item => historyFilter === 'all' || item.kind === historyFilter)
        .slice(0, showAllHistory ? undefined : 5);
    const visibleProgress = inProgress.items.slice(0, showAllProgress ? undefined : 3);
    const today = localToday();
    const sortedPlans = React.useMemo(() => {
        const upcoming = planState.items.filter(p => p.outing_date >= today).sort((a, b) => a.outing_date.localeCompare(b.outing_date));
        const past = planState.items.filter(p => p.outing_date < today).sort((a, b) => b.outing_date.localeCompare(a.outing_date));
        return [...upcoming, ...past];
    }, [planState.items, today]);
    const visiblePlans = sortedPlans.slice(0, showAllPlans ? undefined : 3);

    const startGpxImport = async (zone: ZoneDto): Promise<void> => {
        setGpxPickerOpen(false);
        await zoneTabs.openZone({ zoneId: zone.id, zoneName: zone.name });
        events.requestOpenImportDialog({ kind: 'gpx', zoneId: zone.id });
    };

    const sectionBody = <T,>(state: SectionState<T>, emptyLabel: React.ReactNode, onRetry: () => void, render: (item: T) => React.ReactNode, items: T[]): React.ReactNode => {
        if (state.status === 'loading') {
            return (
                <div className='geoapp-welcome-skeleton' role='status'>
                    <span className='geoapp-welcome-skeleton__line' aria-hidden='true' />
                    <span className='geoapp-welcome-skeleton__line' aria-hidden='true' />
                    <span className='geoapp-welcome-muted'>Chargement…</span>
                </div>
            );
        }
        if (state.status === 'error') {
            return (
                <p className='geoapp-welcome-inline-error' role='status'>
                    <span>{GENERIC_ERROR}</span>
                    <Button variant='ghost' onClick={onRetry}>Réessayer</Button>
                </p>
            );
        }
        if (items.length === 0) {
            return <p className='geoapp-welcome-muted'>{emptyLabel}</p>;
        }
        return (
            <div aria-busy={state.refreshing || undefined}>
                {state.refreshError ? (
                    <p className='geoapp-welcome-inline-error' role='status'>
                        <span>Actualisation impossible.</span>
                        <Button variant='ghost' onClick={onRetry}>Réessayer</Button>
                    </p>
                ) : undefined}
                <ul className='geoapp-welcome-list'>{items.map(render)}</ul>
            </div>
        );
    };

    return (
        <div className='geoapp-dashboard'>
            {/* Actions principales */}
            <div className='geoapp-welcome-primary'>
                <Button variant='primary' className='geoapp-welcome-search' onClick={() => commands.executeCommand('geoapp.universalSearch.open')}>
                    <span aria-hidden='true' className='codicon codicon-search' />
                    Rechercher dans GeoApp
                    <kbd className='geoapp-kbd'>Ctrl+Alt+K</kbd>
                </Button>
                <Button variant='secondary' onClick={() => commands.executeCommand('geoapp.map.toggle')}>
                    <span aria-hidden='true' className='codicon codicon-map' />
                    Ouvrir la carte
                </Button>
                <Button variant='secondary' onClick={() => commands.executeCommand('zones:open')}>
                    <span aria-hidden='true' className='codicon codicon-layers' />
                    Mes zones
                </Button>
                <Button variant='secondary' ref={gpxTrigger} aria-expanded={gpxPickerOpen} aria-controls={gpxPickerOpen ? gpxPickerId : undefined} onClick={() => setGpxPickerOpen(!gpxPickerOpen)}>
                    <span aria-hidden='true' className='codicon codicon-cloud-upload' />
                    Importer un GPX
                </Button>
                <Button variant='secondary' onClick={() => commands.executeCommand('geoapp.outing.plan.open')}>
                    <span aria-hidden='true' className='codicon codicon-checklist' />
                    Checklist de sortie
                </Button>
            </div>

            {/* Cible d'import GPX : zones chargées seulement à la demande */}
            {gpxPickerOpen && (
                <div
                    className='geoapp-welcome-gpx-picker'
                    role='group'
                    aria-label='Zone de destination du GPX'
                    id={gpxPickerId}
                    tabIndex={-1}
                    ref={focusGpxPicker}
                    onKeyDown={e => {
                        if (e.key === 'Escape') {
                            e.preventDefault();
                            e.stopPropagation();
                            closeGpxPicker();
                        }
                    }}
                >
                    <div className='geoapp-welcome-section-head'>
                        <h2 className='geoapp-welcome-section-title'>Choisir la zone de destination</h2>
                        <IconButton icon='codicon-close' label='Fermer le choix de zone' onClick={closeGpxPicker} />
                    </div>
                    {gpxZones.status === 'loading' ? (
                        <p className='geoapp-welcome-muted' role='status'>Chargement des zones…</p>
                    ) : gpxZones.status === 'error' ? (
                        <p className='geoapp-welcome-inline-error' role='status'>
                            <span>{GENERIC_ERROR}</span>
                            <Button variant='ghost' onClick={retryGpxZones}>Réessayer</Button>
                        </p>
                    ) : gpxZones.items.length === 0 ? (
                        <p className='geoapp-welcome-muted'>
                            Créez d’abord une zone pour importer un GPX.
                            <Button variant='ghost' onClick={() => commands.executeCommand('zones:open')}>Ouvrir mes zones</Button>
                        </p>
                    ) : (
                        <ul className='geoapp-welcome-list geoapp-welcome-gpx-zones'>
                            {gpxZones.items.map(zone => (
                                <li key={zone.id}>
                                    <button type='button' className='geoapp-welcome-row' onClick={() => void startGpxImport(zone)} title={zone.name}>
                                        <span className='codicon codicon-layers geoapp-welcome-row-icon' aria-hidden='true' />
                                        <span className='geoapp-welcome-row-name'>{zone.name}</span>
                                    </button>
                                </li>
                            ))}
                        </ul>
                    )}
                </div>
            )}

            <div className='geoapp-welcome-columns'>
                {/* Colonne gauche : activité + outils */}
                <div className='geoapp-welcome-col'>
                    <section className='geoapp-welcome-section' aria-labelledby='geoapp-welcome-activity'>
                        <div className='geoapp-welcome-section-head'>
                            <h2 id='geoapp-welcome-activity' className='geoapp-welcome-section-title'><span aria-hidden='true' className='codicon codicon-history geoapp-welcome-section-icon' />Reprendre mon activité</h2>
                            {history.length > 0 && (
                                <Button variant='ghost' onClick={() => { clearHistory(base); }} title='Effacer l’historique local'>
                                    Effacer
                                </Button>
                            )}
                        </div>
                        {history.length > 0 && (
                            <div className='geoapp-welcome-filters' role='group' aria-label='Filtrer l’historique'>
                                {([['all', 'Tous'], ['zone', 'Zones'], ['cache', 'Géocaches']] as const).map(([value, label]) => (
                                    <Button key={value} variant='ghost' aria-pressed={historyFilter === value} onClick={() => setHistoryFilter(value)}>{label}</Button>
                                ))}
                            </div>
                        )}
                        {history.length === 0 ? (
                            <p className='geoapp-welcome-muted'>
                                Vos dernières zones et fiches ouvertes apparaîtront ici.
                                Commencez par ouvrir <button type='button' className='geoapp-welcome-linklike' onClick={() => commands.executeCommand('zones:open')}>une zone</button> ou <button type='button' className='geoapp-welcome-linklike' onClick={() => commands.executeCommand('geoapp.map.toggle')}>la carte</button>.
                            </p>
                        ) : filteredHistory.length === 0 ? (
                            <p className='geoapp-welcome-muted'>Aucun élément dans ce filtre.</p>
                        ) : (
                            <ul className='geoapp-welcome-list'>
                                {filteredHistory.map(item => (
                                    <li key={`${item.kind}-${item.id}`}>
                                        <button
                                            type='button'
                                            className='geoapp-welcome-row'
                                            title={item.name}
                                            onClick={() => item.kind === 'zone'
                                                ? void zoneTabs.openZone({ zoneId: item.id, zoneName: item.name })
                                                : void cacheTabs.openGeocacheDetails({ geocacheId: item.id, name: item.name })}
                                        >
                                            <span className={`codicon ${item.kind === 'zone' ? 'codicon-layers' : 'codicon-location'} geoapp-welcome-row-icon`} aria-hidden='true' />
                                            <span className='geoapp-welcome-row-name'>{item.gcCode ? `${item.gcCode} — ` : ''}{item.name}</span>
                                            <span className='geoapp-welcome-row-meta'>{timeFormatter.format(new Date(item.at))}</span>
                                        </button>
                                    </li>
                                ))}
                            </ul>
                        )}
                        {history.filter(item => historyFilter === 'all' || item.kind === historyFilter).length > 5 && (
                            <Button variant='ghost' onClick={() => setShowAllHistory(!showAllHistory)}>
                                {showAllHistory ? 'Voir moins' : 'Voir plus'}
                            </Button>
                        )}
                    </section>

                    <DashboardTools api={api} base={base} commands={commands} />
                </div>

                {/* Colonne droite : résolutions + plans */}
                <div className='geoapp-welcome-col'>
                    <section className='geoapp-welcome-section' aria-labelledby='geoapp-welcome-progress'>
                        <div className='geoapp-welcome-section-head'>
                            <h2 id='geoapp-welcome-progress' className='geoapp-welcome-section-title'><span aria-hidden='true' className='codicon codicon-key geoapp-welcome-section-icon' />Résolutions en cours</h2>
                        </div>
                        {sectionBody(
                            inProgress,
                            <>Aucune résolution en cours. Marquez une fiche « en cours » depuis sa page pour la retrouver ici.</>,
                            retryInProgress,
                            item => (
                                <li key={item.id}>
                                    <button
                                        type='button'
                                        className='geoapp-welcome-row'
                                        title={`${item.gc_code} — ${item.name}`}
                                        onClick={() => void cacheTabs.openGeocacheDetails({ geocacheId: item.id, name: item.name })}
                                    >
                                        <span className='codicon codicon-key geoapp-welcome-row-icon' aria-hidden='true' />
                                        <span className='geoapp-welcome-row-name'>{item.gc_code} — {item.name}</span>
                                        <span className='geoapp-welcome-row-meta'>{item.zone_name}</span>
                                    </button>
                                </li>
                            ),
                            visibleProgress
                        )}
                        {inProgress.items.length > 3 && (
                            <Button variant='ghost' onClick={() => setShowAllProgress(!showAllProgress)}>
                                {showAllProgress ? 'Voir moins' : 'Voir plus'}
                            </Button>
                        )}
                    </section>

                    <section className='geoapp-welcome-section' aria-labelledby='geoapp-welcome-plans'>
                        <div className='geoapp-welcome-section-head'>
                            <h2 id='geoapp-welcome-plans' className='geoapp-welcome-section-title'><span aria-hidden='true' className='codicon codicon-calendar geoapp-welcome-section-icon' />Plans de sortie</h2>
                        </div>
                        {sectionBody(
                            planState,
                            <>Aucun plan de sortie. Créez une checklist depuis une zone ou une analyse de sortie.</>,
                            retryPlans,
                            plan => (
                                <li key={plan.id}>
                                    <button
                                        type='button'
                                        className='geoapp-welcome-row'
                                        title={plan.zone_name}
                                        onClick={() => commands.executeCommand('geoapp.outing.plan.open', plan.id)}
                                    >
                                        <span className='codicon codicon-checklist geoapp-welcome-row-icon' aria-hidden='true' />
                                        <span className='geoapp-welcome-row-name'>{planDateLabel(plan)} — {plan.zone_name}</span>
                                        <span className='geoapp-welcome-row-meta'>{plan.gc_codes.length} cache{plan.gc_codes.length > 1 ? 's' : ''}</span>
                                    </button>
                                </li>
                            ),
                            visiblePlans
                        )}
                        {sortedPlans.length > 3 && (
                            <Button variant='ghost' onClick={() => setShowAllPlans(!showAllPlans)}>
                                {showAllPlans ? 'Voir moins' : 'Voir plus'}
                            </Button>
                        )}
                    </section>
                </div>
            </div>
        </div>
    );
};
