/**
 * Widget pour l'exécution groupée de plugins sur plusieurs géocaches.
 * 
 * Ce widget permet d'appliquer un même plugin à plusieurs géocaches sélectionnées
 * depuis le GeocachesTable, avec un suivi de progression et une intégration carte.
 * 
 * MODE BATCH :
 * - Plusieurs géocaches sélectionnées (non modifiable)
 * - Sélecteur de plugin unique pour toute la sélection
 * - Exécution séquentielle ou parallèle
 * - Suivi de progression individuel et global
 * - Intégration carte pour visualiser les résultats
 */

import * as React from '@theia/core/shared/react';
import { injectable, inject, postConstruct } from '@theia/core/shared/inversify';
import { ReactWidget } from '@theia/core/lib/browser/widgets/react-widget';
import { MessageService } from '@theia/core/lib/common/message-service';
import { ApplicationShell, WidgetManager, ConfirmDialog } from '@theia/core/lib/browser';
import { Plugin, PluginDetails } from '../common/plugin-protocol';
import { BatchTaskListEntry, PluginsServiceImpl } from './services/plugins-service';
import { StatusIcon } from './status-icon';
import { renderInputField } from './plugin-executor-form';
import { BatchGeocacheContext, BatchGeocacheResult } from './batch-types';
import { formatGeocachingCoordinates, isBatchResultRateLimited, toBatchMapGeocaches } from './batch-utils';
import { BatchResultRow } from './batch-result-row';

/**
 * Dispatche un événement pour afficher une coordonnée détectée sur la carte.
 * Utilise le même système d'événements que le plugin-executor-widget.
 */
function dispatchCoordinateToMap(
    gcCode: string,
    geocacheId: number,
    geocacheName: string,
    coordinates: { latitude: number; longitude: number; formatted: string },
    pluginName: string,
    sourceResultText?: string
): void {
    window.dispatchEvent(new CustomEvent('geoapp-map-highlight-coordinate', {
        detail: {
            gcCode: gcCode,
            geocacheId: geocacheId,
            pluginName: pluginName,
            coordinates: {
                latitude: coordinates.latitude,
                longitude: coordinates.longitude,
                formatted: coordinates.formatted
            },
            autoSaved: false,
            replaceExisting: false,
            // Utiliser le nom de la géocache pour l'affichage dans la popup de carte
            waypointTitle: geocacheName,
            waypointNote: sourceResultText || `Coordonnées détectées par ${pluginName}`,
            sourceResultText: sourceResultText
        }
    }));
}

/**
 * Configuration initiale du widget batch
 */
export interface BatchPluginExecutorConfig {
    geocaches: BatchGeocacheContext[];
    zoneId: number;
    zoneName?: string;
}

/**
 * État global de l'exécution batch
 */
export interface BatchExecutionState {
    plugin: string | null;
    pluginDetails: PluginDetails | null;
    formInputs: Record<string, any>;
    results: BatchGeocacheResult[];
    globalProgress: number; // 0-100
    isExecuting: boolean;
    isPaused: boolean;
    currentGeocacheIndex: number;
    executionMode: 'sequential' | 'parallel';
    maxConcurrency: number;
    startTime?: Date;
    endTime?: Date;
}

@injectable()
export class BatchPluginExecutorWidget extends ReactWidget {
    static readonly ID = 'batch-plugin-executor-widget';
    static readonly LABEL = 'Batch Plugin Executor';

    @inject(PluginsServiceImpl)
    protected readonly pluginsService!: PluginsServiceImpl;

    @inject(MessageService)
    protected readonly messageService!: MessageService;

    @inject(ApplicationShell)
    protected readonly shell!: ApplicationShell;

    @inject(WidgetManager)
    protected readonly widgetManager!: WidgetManager;

    private config: BatchPluginExecutorConfig | null = null;

    private readonly initializeEventHandler = (event: any): void => {
        const detail = event.detail;
        if (detail && detail.geocaches) {
            this.initialize(detail);
        }
    };

    @postConstruct()
    protected init(): void {
        this.id = BatchPluginExecutorWidget.ID;
        this.title.label = BatchPluginExecutorWidget.LABEL;
        this.title.caption = BatchPluginExecutorWidget.LABEL;
        this.title.closable = true;
        this.title.iconClass = 'fa fa-layer-group';
        this.update();

        // Écouter l'événement d'initialisation personnalisé
        this.setupEventListeners();
    }

    /**
     * Configure les écouteurs d'événements pour l'initialisation
     */
    private setupEventListeners(): void {
        window.addEventListener('batch-executor-initialize', this.initializeEventHandler);
    }

    dispose(): void {
        window.removeEventListener('batch-executor-initialize', this.initializeEventHandler);
        super.dispose();
    }

    /**
     * Initialise le widget avec la configuration batch
     */
    public initialize(config: BatchPluginExecutorConfig): void {
        this.config = config;
        this.title.label = `Batch: ${config.geocaches.length} géocaches`;
        this.update();
    }

    protected render(): React.ReactNode {
        if (!this.config) {
            return (
                <div className='batch-plugin-executor-container' style={{ padding: '20px', textAlign: 'center' }}>
                    <div><StatusIcon status='running' /> Initialisation...</div>
                    <div style={{ fontSize: '12px', opacity: 0.7, marginTop: '10px' }}>
                        En attente de configuration
                    </div>
                </div>
            );
        }

        return <BatchPluginExecutorComponent
            key={this.config.geocaches.map(g => g.id).join('-')}
            config={this.config}
            pluginsService={this.pluginsService}
            messageService={this.messageService}
            shell={this.shell}
            widgetManager={this.widgetManager}
        />;
    }
}

/**
 * Composant React pour l'interface d'exécution batch
 */
const BatchPluginExecutorComponent: React.FC<{
    config: BatchPluginExecutorConfig;
    pluginsService: PluginsServiceImpl;
    messageService: MessageService;
    shell: ApplicationShell;
    widgetManager: WidgetManager;
}> = ({ config, pluginsService, messageService, shell, widgetManager }) => {
    
    // État initial
    const [state, setState] = React.useState<BatchExecutionState>(() => ({
        plugin: null,
        pluginDetails: null,
        formInputs: {},
        results: config.geocaches.map(g => ({
            geocacheId: g.id,
            gcCode: g.gc_code,
            name: g.name,
            status: 'pending'
        })),
        globalProgress: 0,
        isExecuting: false,
        isPaused: false,
        currentGeocacheIndex: 0,
        executionMode: 'sequential',
        maxConcurrency: 3
    }));

    // Tâche batch en cours (null = aucune). Les ids permettent de distinguer
    // une exécution complète d'une relance ciblée sur les erreurs.
    const [currentRun, setCurrentRun] = React.useState<{ taskId: string; geocacheIds: number[] } | null>(null);
    const [resultFilter, setResultFilter] = React.useState<'all' | 'coordinates' | 'errors'>('all');

    const originalGeocacheById = React.useMemo(() => {
        const map = new Map<number, BatchGeocacheContext>();
        config.geocaches.forEach(g => {
            map.set(g.id, g);
        });
        return map;
    }, [config.geocaches]);

    // Ref miroir pour les reprises asynchrones : l'effet de reprise ne s'exécute
    // qu'une fois au montage, mais doit respecter une éventuelle exécution
    // démarrée entre-temps par l'utilisateur.
    const currentRunRef = React.useRef<{ taskId: string; geocacheIds: number[] } | null>(null);
    React.useEffect(() => {
        currentRunRef.current = currentRun;
    }, [currentRun]);

    // Reprendre le suivi si un batch serveur porte exactement la même sélection.
    // Le composant est remonté à chaque nouvelle sélection grâce à sa `key`, cet
    // effet doit donc rester volontairement limité au montage initial.
    React.useEffect(() => {
        let cancelled = false;

        const resumeRunningBatch = async (): Promise<void> => {
            let tasks: BatchTaskListEntry[];
            try {
                tasks = await pluginsService.listBatchTasks();
            } catch {
                return; // Reprise best-effort : aucune erreur utilisateur.
            }

            if (cancelled || currentRunRef.current) {
                return;
            }

            const selectionIds = new Set(config.geocaches.map(g => g.id));
            const startedAtTime = (value: string | null | undefined): number => {
                const time = value ? Date.parse(value) : 0;
                return Number.isFinite(time) ? time : 0;
            };

            const candidates = tasks
                .filter(entry => (entry.status === 'running' || entry.status === 'pending') && Array.isArray(entry.geocache_ids))
                .sort((a, b) => startedAtTime(b.started_at) - startedAtTime(a.started_at));

            for (const entry of candidates) {
                const entryIds = new Set(entry.geocache_ids);
                const exactMatch = entryIds.size === selectionIds.size
                    && [...selectionIds].every(id => entryIds.has(id));
                if (!exactMatch) {
                    continue;
                }
                if (cancelled || currentRunRef.current) {
                    return;
                }

                const geocacheIds = [...entry.geocache_ids];
                const run = { taskId: entry.task_id, geocacheIds };
                currentRunRef.current = run;
                setCurrentRun(run);
                setState(prev => ({ ...prev, plugin: entry.plugin_name }));
                messageService.info('Reprise du suivi de l\'exécution en cours');
                break;
            }
        };

        void resumeRunningBatch();

        return () => {
            cancelled = true;
        };
    }, []);

    // Charger les géocaches sur la carte batch dédiée : l'événement window est
    // relayé par l'extension zones, qui ouvre ou recharge la carte batch via sa
    // MapWidgetFactory (pas de dépendance directe entre extensions).
    React.useEffect(() => {
        if (config.geocaches.length > 0) {
            const mapGeocaches = toBatchMapGeocaches(config.geocaches);
            window.dispatchEvent(new CustomEvent('geoapp-batch-open-map', {
                detail: { geocaches: mapGeocaches }
            }));
        }
    }, [config.geocaches]);

    // Référence pour suivre les coordonnées déjà dispatchées (évite les doublons)
    const dispatchedCoordinatesRef = React.useRef<Set<string>>(new Set());

    // Mettre à jour les coordonnées détectées sur la carte au fur et à mesure
    React.useEffect(() => {
        state.results.forEach(result => {
            if (result.coordinates && result.status === 'completed') {
                // Créer une clé unique pour cette coordonnée
                const coordKey = `${result.gcCode}-${result.coordinates.latitude}-${result.coordinates.longitude}`;
                
                // Ne dispatcher que si pas déjà fait
                if (!dispatchedCoordinatesRef.current.has(coordKey)) {
                    dispatchedCoordinatesRef.current.add(coordKey);
                    
                    // Récupérer le texte source si disponible
                    const sourceText = result.result?.results?.[0]?.text_output;
                    
                    dispatchCoordinateToMap(
                        result.gcCode,
                        result.geocacheId,
                        result.name,
                        result.coordinates,
                        state.plugin || 'Batch Plugin',
                        sourceText
                    );
                }
            }
        });
    }, [state.results, state.plugin]);

    // Polling du statut de la tâche batch : setTimeout récursif, annulé au démontage
    // du composant ou lorsqu'une nouvelle tâche remplace la précédente.
    React.useEffect(() => {
        if (!currentRun) {
            return;
        }
        const taskId = currentRun.taskId;

        // Pont vers le centre de tâches (zones) : événement DOM, aucune dépendance.
        let lastReported = 'running';
        const reportActivity = (status: string, percentage?: number, paused = false, failed = 0): void => {
            lastReported = status;
            window.dispatchEvent(new CustomEvent('geoapp-batch-activity', {
                detail: { taskId, status, percentage, paused, failed, total: currentRun.geocacheIds.length }
            }));
        };
        reportActivity('running');

        let cancelled = false;
        let timeoutId: number | undefined;
        let consecutiveErrors = 0;

        const isTerminalStatus = (s: string): boolean => s === 'completed' || s === 'failed' || s === 'cancelled';

        const applyBatchStatus = (status: any, terminal: boolean): void => {
            // Mettre à jour l'état avec les résultats du batch. Les géocaches
            // absentes de cette tâche (notamment lors d'une relance partielle)
            // conservent leur résultat précédent au lieu de repasser en pending.
            setState(prev => {
                const backendResults = Array.isArray(status.results) ? status.results : [];
                const updatedResults = config.geocaches.map(geocache => {
                    const backendResult = backendResults.find((r: any) => r.geocache_id === geocache.id);
                    if (!backendResult) {
                        const previousResult = prev.results.find(r => r.geocacheId === geocache.id);
                        return previousResult || {
                            geocacheId: geocache.id,
                            gcCode: geocache.gc_code,
                            name: geocache.name,
                            status: 'pending' as const
                        };
                    }

                    return {
                        geocacheId: geocache.id,
                        gcCode: geocache.gc_code,
                        name: geocache.name,
                        status: backendResult.status || 'pending',
                        result: backendResult.result,
                        error: backendResult.error,
                        coordinates: backendResult.coordinates,
                        executionTime: backendResult.execution_time,
                        startedAt: backendResult.started_at ? new Date(backendResult.started_at) : undefined,
                        completedAt: backendResult.completed_at ? new Date(backendResult.completed_at) : undefined
                    };
                });

                return {
                    ...prev,
                    results: updatedResults,
                    globalProgress: status.progress?.percentage || 0,
                    currentGeocacheIndex: status.progress?.completed || 0,
                    isExecuting: terminal ? false : status.status === 'running' || status.status === 'pending',
                    isPaused: !!status.paused,
                    endTime: terminal ? new Date() : undefined
                };
            });
        };

        const poll = async (): Promise<void> => {
            if (cancelled) {
                return;
            }

            let terminal = false;
            try {
                const lightStatus = await pluginsService.getBatchStatus(taskId, true);
                consecutiveErrors = 0;

                if (cancelled) {
                    return;
                }

                terminal = isTerminalStatus(lightStatus.status);
                let statusToApply = lightStatus;

                // Le payload light suffit au suivi, mais volontairement pas à
                // l'affichage final (images et résultats complets). Un statut
                // terminal déclenche donc une unique récupération complète. Si
                // elle échoue, le payload light est tout de même appliqué pour
                // ne jamais perdre l'état terminal.
                if (terminal) {
                    try {
                        statusToApply = await pluginsService.getBatchStatus(taskId, false);
                        if (cancelled) {
                            return;
                        }
                    } catch (finalFetchError) {
                        console.error('Erreur lors de la récupération finale complète du batch:', finalFetchError);
                    }
                }

                applyBatchStatus(statusToApply, terminal);
                const failedCount = typeof statusToApply.progress?.failed === 'number'
                    ? statusToApply.progress.failed
                    : (Array.isArray(statusToApply.results) ? statusToApply.results.filter((r: any) => r.status === 'failed').length : 0);
                reportActivity(statusToApply.status, statusToApply.progress?.percentage, !!statusToApply.paused, failedCount);

                // Arrêter le polling si la tâche est terminée
                if (terminal) {
                    messageService.info(`Exécution batch terminée: ${statusToApply.status}`);
                    return;
                }
            } catch (error) {
                if (cancelled) {
                    return;
                }
                consecutiveErrors++;
                console.error('Erreur lors du polling du statut:', error);
                if (consecutiveErrors >= 5) {
                    reportActivity('lost');
                    setState(prev => ({ ...prev, isExecuting: false }));
                    messageService.error('Erreur lors du suivi de l\'exécution batch');
                    return;
                }
            }

            if (!cancelled) {
                timeoutId = window.setTimeout(poll, 1000);
            }
        };

        void poll();

        return () => {
            cancelled = true;
            if (timeoutId !== undefined) {
                window.clearTimeout(timeoutId);
            }
            // Suivi interrompu (widget démonté / relance) : jamais « annulé ».
            if (!isTerminalStatus(lastReported) && lastReported !== 'lost') {
                reportActivity('lost');
            }
        };
    }, [currentRun, config.geocaches, pluginsService, messageService]);

    const [plugins, setPlugins] = React.useState<Plugin[]>([]);
    const [isLoadingPlugins, setIsLoadingPlugins] = React.useState(false);

    const loadPlugins = React.useCallback(async () => {
        setIsLoadingPlugins(true);
        try {
            const availablePlugins = await pluginsService.listPlugins({ enabled: true });
            setPlugins(availablePlugins);
            setState(prev => {
                const pluginDisappeared = !!prev.plugin
                    && !availablePlugins.some(plugin => plugin.name === prev.plugin);
                if (!pluginDisappeared) {
                    return prev;
                }
                // Le plugin sélectionné a été désactivé ou supprimé : la sélection ne doit pas survivre à la liste fraîche.
                return { ...prev, plugin: '', pluginDetails: null };
            });
        } catch (error) {
            messageService.error(`Erreur lors du chargement des plugins: ${error}`);
        } finally {
            setIsLoadingPlugins(false);
        }
    }, [pluginsService, messageService]);

    // Charger les plugins disponibles
    React.useEffect(() => {
        void loadPlugins();
    }, [loadPlugins]);

    // Recharger la liste dès que l'ensemble des plugins change.
    React.useEffect(() => {
        const disposable = pluginsService.onDidChangePlugins(() => {
            void loadPlugins();
        });
        return () => disposable.dispose();
    }, [pluginsService, loadPlugins]);

    // Charger les détails du plugin sélectionné
    const loadPluginDetails = async (pluginName: string) => {
        try {
            const details = await pluginsService.getPlugin(pluginName);
            const initialInputs = generateInitialInputs(details, config.geocaches);
            
            setState(prev => ({
                ...prev,
                pluginDetails: details,
                formInputs: initialInputs,
                results: prev.results.map(r => ({ ...r, status: 'pending' as const }))
            }));
        } catch (error) {
            messageService.error(`Erreur lors du chargement du plugin: ${error}`);
        }
    };

    // Générer les inputs initiaux basés sur le contexte
    const generateInitialInputs = (details: PluginDetails, geocaches: BatchGeocacheContext[]): Record<string, any> => {
        const inputs: Record<string, any> = {};
        
        if (!details.input_schema?.properties) {
            return inputs;
        }

        // Pour le mode batch, on utilise des valeurs génériques
        for (const [key, schema] of Object.entries(details.input_schema.properties)) {
            const prop = schema as any;
            const metadataInputType = details.metadata?.input_types?.[key];
            const defaultValueSource = prop.default_value_source || metadataInputType?.default_value_source;

            if (defaultValueSource === 'geocache_description' && geocaches.length === 1) {
                // Si une seule géocache, on peut pré-remplir
                inputs[key] = geocaches[0].description || '';
            } else if (prop.default !== undefined) {
                inputs[key] = prop.default;
            } else if (prop.enum && prop.enum.length > 0) {
                // Enum sans défaut : sélectionner la première valeur
                inputs[key] = prop.enum[0];
            } else if (prop.type === 'string') {
                inputs[key] = '';
            } else if (prop.type === 'boolean') {
                inputs[key] = false;
            }
            // number/integer sans défaut : undefined — la valeur n'est pas
            // sérialisée dans le POST et le plugin applique son propre défaut.
        }

        return inputs;
    };

    // Gérer le changement de plugin
    const handlePluginChange = (pluginName: string) => {
        setState(prev => ({ ...prev, plugin: pluginName }));
        if (pluginName) {
            loadPluginDetails(pluginName);
        }
    };

    // Gérer le changement des inputs
    const handleInputChange = (key: string, value: any) => {
        setState(prev => ({
            ...prev,
            formInputs: { ...prev.formInputs, [key]: value }
        }));
    };

    const normalizeInputsForPlugin = (inputs: Record<string, any>, details: PluginDetails): { normalizedInputs: Record<string, any>; warnings: string[] } => {
        const textHandling = (details.metadata as any)?.text_handling;
        if (!textHandling) {
            return { normalizedInputs: inputs, warnings: [] };
        }

        const modeValue = typeof inputs.mode === 'string' ? inputs.mode.toLowerCase() : undefined;
        const shouldNormalizeTextField = modeValue === undefined || modeValue === 'encode';

        const fields: string[] = Array.isArray(textHandling.fields) && textHandling.fields.length
            ? textHandling.fields
            : ['text'];

        const fieldsToNormalize = shouldNormalizeTextField ? [...fields] : fields.filter(f => f !== 'text');
        if (
            typeof inputs.key === 'string' &&
            !fieldsToNormalize.includes('key') &&
            (((details.metadata as any)?.input_types?.key?.type === 'string') || (details.input_schema as any)?.properties?.key?.type === 'string')
        ) {
            fieldsToNormalize.push('key');
        }
        if (fieldsToNormalize.length === 0) {
            return { normalizedInputs: inputs, warnings: [] };
        }

        const allowedCharacters = typeof textHandling.allowed_characters === 'string' ? textHandling.allowed_characters : '';
        const allowedCharactersSet = new Set<string>([...allowedCharacters]);

        const allowedRanges: Array<{ start: number; end: number }> = [];
        if (Array.isArray(textHandling.allowed_ranges)) {
            for (const range of textHandling.allowed_ranges) {
                if (typeof range !== 'string') {
                    continue;
                }
                const parts = range.split('-');
                if (parts.length !== 2) {
                    continue;
                }
                const start = parseInt(parts[0], 16);
                const end = parseInt(parts[1], 16);
                if (Number.isFinite(start) && Number.isFinite(end)) {
                    allowedRanges.push({ start, end });
                }
            }
        }

        const unknownPolicy = typeof textHandling.unknown_char_policy === 'string' ? textHandling.unknown_char_policy : 'warn_keep';
        const normalizeConfig = (textHandling.normalize && typeof textHandling.normalize === 'object') ? textHandling.normalize : {};
        const removeDiacritics = !!normalizeConfig.remove_diacritics;
        const caseMode = typeof normalizeConfig.case === 'string' ? normalizeConfig.case : 'preserve';
        const mapCharacters = (normalizeConfig.map_characters && typeof normalizeConfig.map_characters === 'object') ? normalizeConfig.map_characters : {};

        const isCharAllowed = (ch: string): boolean => {
            if (allowedCharactersSet.has(ch)) {
                return true;
            }
            if (allowedRanges.length === 0) {
                return true;
            }
            const code = ch.codePointAt(0);
            if (code === undefined) {
                return false;
            }
            return allowedRanges.some(r => code >= r.start && code <= r.end);
        };

        const normalizeText = (value: string): { text: string; warnings: string[] } => {
            const localWarnings: string[] = [];

            let mapped = '';
            for (const ch of value) {
                const replacement = (mapCharacters as any)[ch];
                mapped += typeof replacement === 'string' ? replacement : ch;
            }

            let normalized = mapped;
            if (removeDiacritics) {
                const before = normalized;
                normalized = normalized.normalize('NFD').replace(/[\u0300-\u036f]/g, '');
                if (before !== normalized) {
                    localWarnings.push('Certains caractères accentués ont été normalisés (ex: é → e).');
                }
            }

            if (caseMode === 'upper') {
                normalized = normalized.toUpperCase();
            } else if (caseMode === 'lower') {
                normalized = normalized.toLowerCase();
            }

            const unsupported = new Set<string>();
            let output = '';
            for (const ch of normalized) {
                if (isCharAllowed(ch)) {
                    output += ch;
                    continue;
                }

                unsupported.add(ch);
                if (unknownPolicy === 'strip') {
                    continue;
                }
                output += ch;
            }

            const unsupportedList = [...unsupported].sort();
            if (unsupportedList.length > 0) {
                if (unknownPolicy === 'error') {
                    throw new Error(`Caractères non supportés par le plugin: ${unsupportedList.join('')}`);
                }
                if (unknownPolicy === 'warn_keep' || unknownPolicy === 'strip') {
                    localWarnings.push(`Caractères non supportés par le plugin: ${unsupportedList.join('')}`);
                }
            }

            return { text: output, warnings: localWarnings };
        };

        const warnings: string[] = [];
        const out: Record<string, any> = { ...inputs };

        for (const field of fieldsToNormalize) {
            const value = out[field];
            if (typeof value !== 'string') {
                continue;
            }
            const result = normalizeText(value);
            out[field] = result.text;
            warnings.push(...result.warnings.map(w => `[${field}] ${w}`));
        }

        return { normalizedInputs: out, warnings };
    };

    // Démarrer une exécution batch, complète ou limitée à un sous-ensemble
    // (relance des erreurs). Le même chemin de validation/normalisation est
    // utilisé dans les deux cas.
    const startBatchExecution = async (geocacheIds: number[]) => {
        if (!state.plugin || !state.pluginDetails) {
            messageService.error('Veuillez sélectionner un plugin');
            return;
        }
        if (geocacheIds.length === 0) {
            messageService.info('Aucune géocache à relancer');
            return;
        }

        const geocacheIdSet = new Set(geocacheIds);
        const resultsBeforeStart = state.results;

        // Préparer la requête batch
        const kinds = state.pluginDetails.metadata?.kinds as string[] | undefined;
        const includeImages = Array.isArray(kinds) && kinds.includes('image');
        let inputsToSend = { ...state.formInputs };

        try {
            const normalization = normalizeInputsForPlugin(inputsToSend, state.pluginDetails);
            inputsToSend = normalization.normalizedInputs;
            for (const warning of normalization.warnings) {
                messageService.warn(warning);
            }
        } catch (error: any) {
            const errorMsg = error?.message || String(error);
            messageService.error(errorMsg);
            return;
        }

        // Feedback visuel immédiat : seules les lignes incluses dans cette
        // exécution repassent à pending ; les autres conservent leurs résultats.
        setState(prev => ({
            ...prev,
            isExecuting: true,
            isPaused: false,
            startTime: new Date(),
            endTime: undefined,
            results: prev.results.map(result => geocacheIdSet.has(result.geocacheId)
                ? {
                    geocacheId: result.geocacheId,
                    gcCode: result.gcCode,
                    name: result.name,
                    status: 'pending' as const
                }
                : result)
        }));

        try {
            messageService.info(`Démarrage de l'exécution batch sur ${geocacheIds.length} géocache(s)`);

            const batchRequest = {
                plugin_name: state.plugin,
                geocache_ids: geocacheIds,
                inputs: inputsToSend,
                options: {
                    execution_mode: state.executionMode,
                    max_concurrency: state.maxConcurrency,
                    detect_coordinates: true,
                    include_images: includeImages
                }
            };

            // Démarrer la tâche batch
            const batchResponse = await pluginsService.executeBatch(batchRequest);
            const newTaskId = batchResponse.task_id;

            // Éviter qu'une coordonnée re-détectée sur une ligne relancée soit
            // ignorée à cause du tracking anti-doublon de la tentative précédente.
            resultsBeforeStart.forEach(result => {
                if (geocacheIdSet.has(result.geocacheId) && result.coordinates) {
                    const coordKey = `${result.gcCode}-${result.coordinates.latitude}-${result.coordinates.longitude}`;
                    dispatchedCoordinatesRef.current.delete(coordKey);
                }
            });

            messageService.info(`Tâche batch démarrée: ${newTaskId}`);

            // Le polling du statut est déclenché par l'effet sur currentRun.
            const run = { taskId: newTaskId, geocacheIds: [...geocacheIds] };
            currentRunRef.current = run;
            setCurrentRun(run);

        } catch (error) {
            console.error('Erreur lors de l\'exécution batch:', error);
            messageService.error(`Erreur: ${error}`);
            setState(prev => ({ ...prev, isExecuting: false, results: resultsBeforeStart }));
        }
    };

    // Démarrer l'exécution batch complète
    const handleStartExecution = async () => {
        await startBatchExecution(config.geocaches.map(g => g.id));
    };

    // Mettre en pause/reprendre
    const handlePauseResume = async () => {
        if (!currentRun) {
            return;
        }

        try {
            const data = state.isPaused
                ? await pluginsService.resumeBatchTask(currentRun.taskId)
                : await pluginsService.pauseBatchTask(currentRun.taskId);
            setState(prev => ({ ...prev, isPaused: !!data.paused }));
            messageService.info(state.isPaused ? 'Reprise de l\'exécution' : 'Exécution mise en pause');
        } catch (error) {
            console.error('Erreur lors de la pause/reprise du batch:', error);
            messageService.error(`Erreur lors de la pause/reprise de l'exécution: ${error}`);
        }
    };

    // Arrêter l'exécution
    const handleStop = async () => {
        if (!currentRun) {
            return;
        }

        try {
            await pluginsService.cancelBatchTask(currentRun.taskId);

            // Le polling n'est pas arrêté ici : il se terminera de lui-même
            // lorsque le statut backend atteindra 'cancelled'.
            messageService.info('Annulation de l\'exécution demandée');
        } catch (error) {
            console.error('Erreur lors de l\'annulation du batch:', error);
            messageService.error(`Erreur lors de l'annulation de l'exécution: ${error}`);
        }
    };

    // Réinitialiser
    const handleReset = () => {
        // Réinitialiser le tracking des coordonnées dispatchées
        dispatchedCoordinatesRef.current.clear();
        
        setState(prev => ({
            ...prev,
            results: config.geocaches.map(g => ({
                geocacheId: g.id,
                gcCode: g.gc_code,
                name: g.name,
                status: 'pending' as const
            })),
            globalProgress: 0,
            isExecuting: false,
            isPaused: false,
            currentGeocacheIndex: 0,
            startTime: undefined,
            endTime: undefined
        }));
    };

    // Calculer les statistiques
    const stats = React.useMemo(() => {
        const completed = state.results.filter(r => r.status === 'completed').length;
        const errors = state.results.filter(r => r.status === 'error').length;
        const pending = state.results.filter(r => r.status === 'pending').length;
        const executing = state.results.filter(r => r.status === 'executing').length;
        const rateLimited = state.results.filter(isBatchResultRateLimited).length;
        
        return { completed, errors, pending, executing, rateLimited };
    }, [state.results]);

    const retryableResults = React.useMemo(() =>
        state.results.filter(r => r.status === 'error' || isBatchResultRateLimited(r)),
    [state.results]);

    const filteredResults = React.useMemo(() => {
        if (resultFilter === 'coordinates') {
            return state.results.filter(r => !!r.coordinates);
        }
        if (resultFilter === 'errors') {
            return state.results.filter(r => r.status === 'error' || isBatchResultRateLimited(r));
        }
        return state.results;
    }, [state.results, resultFilter]);

    const handleRetryErrors = () => {
        void startBatchExecution(retryableResults.map(r => r.geocacheId));
    };

    const handleExportResults = () => {
        try {
            const exportPayload = {
                exported_at: new Date().toISOString(),
                plugin: state.plugin,
                zone: config.zoneName ?? null,
                results: state.results.map(r => ({
                    gc_code: r.gcCode,
                    name: r.name,
                    status: r.status,
                    coordinates: r.coordinates ?? null,
                    error: r.error ?? null,
                    summary: (r as any).result?.summary ?? null
                }))
            };

            const now = new Date();
            const pad = (value: number): string => String(value).padStart(2, '0');
            const timestamp = `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}`;
            const fileName = `batch-results-${timestamp}.json`;
            const blob = new Blob([JSON.stringify(exportPayload, null, 2)], { type: 'application/json' });
            const url = URL.createObjectURL(blob);
            const anchor = document.createElement('a');
            anchor.href = url;
            anchor.download = fileName;
            document.body.appendChild(anchor);
            anchor.click();
            anchor.remove();
            window.setTimeout(() => URL.revokeObjectURL(url), 0);

            messageService.info(`Résultats exportés: ${fileName}`);
        } catch (error) {
            console.error('[BatchPluginExecutor] Erreur lors de l\'export des résultats:', error);
            messageService.error(`Erreur lors de l'export des résultats: ${error}`);
        }
    };

    const ensureGeocacheDetailsWidget = async (geocacheId: number, name?: string): Promise<void> => {
        try {
            const widget: any = await widgetManager.getOrCreateWidget('geocache.details.widget');

            if (widget && typeof widget.setGeocache === 'function') {
                widget.setGeocache({ geocacheId, name });
            }

            if (!widget.isAttached) {
                await shell.addWidget(widget, { area: 'main' });
            }

            await shell.activateWidget(widget.id);
        } catch (error) {
            console.error('[BatchPluginExecutor] Impossible d\'ouvrir les détails de la géocache pour le waypoint:', error);
            messageService.error('Impossible d\'ouvrir la géocache pour créer le waypoint');
        }
    };

    const createWaypointFromBatchResult = async (result: BatchGeocacheResult, autoSave: boolean): Promise<void> => {
        if (!result.coordinates) {
            messageService.error('Ce résultat ne contient pas de coordonnées valides');
            return;
        }

        try {
            // S'assurer que le widget de détails de la géocache est ouvert et chargé
            await ensureGeocacheDetailsWidget(result.geocacheId, result.name);

            const coords = result.coordinates;
            const gcCoords = formatGeocachingCoordinates(coords.latitude, coords.longitude);

            const sourceText = result.result?.results?.[0]?.text_output || coords.formatted;
            const note = `Coordonnées détectées par ${state.plugin || 'Batch Plugin'}\n\n${sourceText || ''}`;
            const title = result.name || `Résultat pour ${result.gcCode}`;

            const dispatchEvent = () => {
                window.dispatchEvent(new CustomEvent('geoapp-plugin-add-waypoint', {
                    detail: {
                        gcCoords,
                        pluginName: state.plugin || 'Batch Plugin',
                        geocache: result.gcCode ? { gcCode: result.gcCode, name: result.name } : undefined,
                        waypointTitle: title,
                        waypointNote: note,
                        sourceResultText: sourceText,
                        decimalLatitude: coords.latitude,
                        decimalLongitude: coords.longitude,
                        autoSave
                    }
                }));
            };

            if (autoSave) {
                // Pour l'autoSave, la géocacheId est suffisante, on peut déclencher immédiatement
                dispatchEvent();
            } else {
                // Pour le formulaire éditable, laisser un court délai pour que le formulaire se monte
                setTimeout(() => {
                    dispatchEvent();
                }, 300);
            }

            if (autoSave) {
                messageService.info(`${title} validé automatiquement en waypoint`);
            } else {
                messageService.info(`${title}: formulaire de waypoint ouvert`);
            }

        } catch (error) {
            console.error('[BatchPluginExecutor] Erreur lors de la création du waypoint depuis le batch:', error);
            messageService.error('Erreur lors de la création du waypoint');
        }
    };

    const openGeocachePage = (geocacheId: number) => {
        try {
            window.dispatchEvent(new CustomEvent('geoapp-open-geocache-details', {
                detail: { geocacheId }
            }));
        } catch (error) {
            console.error('[BatchPluginExecutor] Failed to dispatch geoapp-open-geocache-details event', error);
        }
    };

    const applyDetectedCoordinatesAsCorrected = async (geocacheId: number, coordinatesRaw: string): Promise<boolean> => {
        try {
            const sanitized = coordinatesRaw.replace(/'/g, '').replace(/\s+/g, ' ').trim();
            const response = await fetch(`${pluginsService.getApiBaseUrl()}/api/geocaches/${geocacheId}/coordinates`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                credentials: 'include',
                body: JSON.stringify({ coordinates_raw: sanitized })
            });

            if (!response.ok) {
                const errorData = await response.json().catch(() => ({}));
                throw new Error(errorData.error || `HTTP ${response.status}`);
            }

            messageService.info('Coordonnées corrigées mises à jour pour cette géocache');
            return true;
        } catch (error) {
            console.error('[BatchPluginExecutor] Erreur lors de la mise à jour des coordonnées corrigées:', error);
            messageService.error(`Erreur lors de la mise à jour des coordonnées: ${error}`);
            return false;
        }
    };

    const handleApplyAllDetectedCoordinates = async () => {
        const targets = state.results.filter(r => r.coordinates);

        if (targets.length === 0) {
            messageService.info('Aucune coordonnée trouvée à appliquer');
            return;
        }

        const dialog = new ConfirmDialog({
            title: 'Appliquer les coordonnées trouvées',
            msg: `Voulez-vous appliquer les coordonnées trouvées à ${targets.length} géocache(s) ?`,
            ok: 'Confirmer',
            cancel: 'Annuler'
        });

        const confirmed = await dialog.open();
        if (!confirmed) {
            return;
        }

        let successCount = 0;
        let errorCount = 0;

        for (const result of targets) {
            const coords = result.coordinates!;
            const normalizedGcCoords = formatGeocachingCoordinates(coords.latitude, coords.longitude);
            const ok = await applyDetectedCoordinatesAsCorrected(result.geocacheId, normalizedGcCoords);
            if (ok) {
                successCount++;
            } else {
                errorCount++;
            }
        }

        if (successCount > 0) {
            messageService.info(`Coordonnées appliquées pour ${successCount} géocache(s)`);
        }
        if (errorCount > 0) {
            messageService.warn(`Échec de l'application des coordonnées pour ${errorCount} géocache(s)`);
        }
    };

    const handleCreateAllWaypointsFromDetectedCoordinates = async () => {
        const targets = state.results.filter(r => r.coordinates);

        if (targets.length === 0) {
            messageService.info('Aucune coordonnée trouvée pour créer des waypoints');
            return;
        }

        const dialog = new ConfirmDialog({
            title: 'Créer les waypoints détectés',
            msg: `Créer automatiquement un waypoint pour ${targets.length} géocache(s) avec les coordonnées trouvées ?`,
            ok: 'Créer',
            cancel: 'Annuler'
        });

        const confirmed = await dialog.open();
        if (!confirmed) {
            return;
        }

        let successCount = 0;
        let errorCount = 0;

        for (const result of targets) {
            if (!result.coordinates) {
                continue;
            }

            try {
                const coords = result.coordinates;
                const gcCoords = formatGeocachingCoordinates(coords.latitude, coords.longitude);
                const sourceText = result.result?.results?.[0]?.text_output || coords.formatted;

                const payload = {
                    name: result.name || `Waypoint détecté - ${result.gcCode}`,
                    gc_coords: gcCoords,
                    note: `Coordonnées détectées par ${state.plugin || 'Batch Plugin'}\n\n${coords.formatted}${sourceText ? `\n\n${sourceText}` : ''}`
                };

                const response = await fetch(`${pluginsService.getApiBaseUrl()}/api/geocaches/${result.geocacheId}/waypoints`, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json'
                    },
                    credentials: 'include',
                    body: JSON.stringify(payload)
                });

                if (!response.ok) {
                    throw new Error(`HTTP ${response.status}`);
                }

                successCount++;
            } catch (error) {
                console.error('[BatchPluginExecutor] Erreur lors de la création automatique du waypoint:', error);
                errorCount++;
            }
        }

        if (successCount > 0) {
            messageService.info(`Waypoints créés automatiquement pour ${successCount} géocache(s)`);
        }
        if (errorCount > 0) {
            messageService.warn(`Échec de la création des waypoints pour ${errorCount} géocache(s)`);
        }
    };

    return (
        <div className='batch-plugin-executor-container' style={{ padding: '16px', height: '100%', display: 'flex', flexDirection: 'column', gap: '16px' }}>
            
            {/* En-tête */}
            <div className='batch-executor-header' style={{ borderBottom: '1px solid var(--theia-panel-border)', paddingBottom: '12px' }}>
                <h3 style={{ margin: 0, display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <span>🔧</span> Exécution groupée de plugins
                </h3>
                <div style={{ fontSize: '14px', opacity: 0.8, marginTop: '4px' }}>
                    {config.zoneName && `Zone: ${config.zoneName} • `}
                    {config.geocaches.length} géocache(s) sélectionnée(s)
                </div>
            </div>

            {/* Configuration du plugin */}
            <div className='batch-plugin-config' style={{ display: 'flex', gap: '16px', flexWrap: 'wrap' }}>
                <div style={{ flex: 1, minWidth: '250px' }}>
                    <label style={{ display: 'block', marginBottom: '4px', fontWeight: 500 }}>Plugin à exécuter</label>
                    <select
                        value={state.plugin || ''}
                        onChange={(e) => handlePluginChange(e.target.value)}
                        disabled={state.isExecuting || isLoadingPlugins}
                        className='theia-select'
                        style={{ width: '100%' }}
                    >
                        <option value="">-- Sélectionner un plugin --</option>
                        {plugins.map(plugin => (
                            <option key={plugin.name} value={plugin.name}>
                                {plugin.name} - {plugin.description}
                            </option>
                        ))}
                    </select>
                </div>

                <div style={{ flex: 1, minWidth: '200px' }}>
                    <label style={{ display: 'block', marginBottom: '4px', fontWeight: 500 }}>Mode d'exécution</label>
                    <select
                        value={state.executionMode}
                        onChange={(e) => setState(prev => ({ ...prev, executionMode: e.target.value as 'sequential' | 'parallel' }))}
                        disabled={state.isExecuting}
                        className='theia-select'
                        style={{ width: '100%' }}
                    >
                        <option value="sequential">Séquentiel (recommandé)</option>
                        <option value="parallel">Parallèle (expérimental)</option>
                    </select>
                </div>

                {state.executionMode === 'parallel' && (
                    <div style={{ width: '90px' }}>
                        <label style={{ display: 'block', marginBottom: '4px', fontWeight: 500 }}>Concurrence</label>
                        <input
                            type='number'
                            min={1}
                            max={10}
                            value={state.maxConcurrency}
                            onChange={(e) => {
                                const parsed = parseInt(e.target.value, 10);
                                const maxConcurrency = Number.isNaN(parsed) ? 3 : Math.min(10, Math.max(1, parsed));
                                setState(prev => ({ ...prev, maxConcurrency }));
                            }}
                            disabled={state.isExecuting}
                            className='theia-input'
                            style={{ width: '90px' }}
                        />
                    </div>
                )}
            </div>

            {/* Paramètres du plugin */}
            {state.pluginDetails && (
                <div className='batch-plugin-params' style={{ background: 'var(--theia-editor-background)', padding: '12px', borderRadius: '4px' }}>
                    <h4 style={{ margin: '0 0 8px 0' }}>📦 Paramètres du plugin: {state.pluginDetails.name}</h4>
                    <p style={{ margin: '0 0 12px 0', fontSize: '13px', opacity: 0.8 }}>{state.pluginDetails.description}</p>
                    
                    {/* Formulaire des paramètres */}
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                        {state.pluginDetails.input_schema && Object.entries(state.pluginDetails.input_schema.properties || {}).map(([key, schema]) => {
                            const prop = schema as any;
                            const metaField = (state.pluginDetails!.metadata as any)?.input_types?.[key];

                            // Champs techniques (hidden) et fichiers : pas de saisie manuelle
                            // pertinente en mode batch, on ne les affiche pas.
                            if (prop.hidden === true || prop.format === 'file') {
                                return undefined;
                            }

                            return (
                                <div key={key} style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                                    <label style={{ fontSize: '13px', fontWeight: 500 }}>{prop.title || key}</label>
                                    {prop.description && (
                                        <div style={{ fontSize: '11px', opacity: 0.7 }}>{prop.description}</div>
                                    )}
                                    {renderInputField(key, prop, state.formInputs[key], handleInputChange, state.isExecuting, metaField, state.formInputs)}
                                </div>
                            );
                        })}
                    </div>
                </div>
            )}

            {/* Contrôles d'exécution */}
            <div className='batch-execution-controls' style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                {!state.isExecuting ? (
                    <button
                        onClick={handleStartExecution}
                        disabled={!state.plugin || !state.pluginDetails}
                        className='theia-button primary'
                    >
                        ▶️ Démarrer l'exécution
                    </button>
                ) : (
                    <>
                        <button
                            onClick={handlePauseResume}
                            className='theia-button secondary'
                        >
                            {state.isPaused ? '▶️ Reprendre' : '⏸️ Pause'}
                        </button>
                        <button
                            onClick={handleStop}
                            className='theia-button secondary'
                            style={{ color: 'var(--theia-errorForeground)' }}
                        >
                            ⏹️ Arrêter
                        </button>
                    </>
                )}
                
                <button
                    onClick={handleReset}
                    disabled={state.isExecuting}
                    className='theia-button secondary'
                >
                    🔄 Réinitialiser
                </button>

                <div style={{ marginLeft: 'auto', fontSize: '13px', opacity: 0.8, display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <span>{stats.completed}</span><StatusIcon status='done' />
                    <span>•</span>
                    <span>{stats.errors}</span><StatusIcon status='error' />
                    <span>•</span>
                    <span>{stats.pending}</span><StatusIcon status='pending' />
                    {stats.rateLimited > 0 ? ` • ${stats.rateLimited} ⚠️ limitée(s)` : ''}
                </div>
            </div>

            {stats.rateLimited > 0 && (
                <div style={{
                    fontSize: '12px',
                    padding: '8px 10px',
                    borderRadius: '4px',
                    border: '1px solid rgba(241, 196, 15, 0.35)',
                    background: 'rgba(241, 196, 15, 0.08)'
                }}>
                    ⚠️ <strong>Le site distant semble saturé</strong> pour {stats.rateLimited} géocache(s). Réessayez plus tard ou relancez en mode séquentiel.
                </div>
            )}

            {/* Barre de progression */}
            {state.isExecuting && (
                <div className='batch-progress-bar' style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px' }}>
                        <span>Progression globale</span>
                        <span>{state.globalProgress}%</span>
                    </div>
                    <div style={{ 
                        height: '8px', 
                        background: 'var(--theia-panel-background)', 
                        borderRadius: '4px', 
                        overflow: 'hidden',
                        border: '1px solid var(--theia-panel-border)'
                    }}>
                        <div 
                            style={{ 
                                height: '100%', 
                                width: `${state.globalProgress}%`, 
                                background: 'var(--theia-activityBar-background)',
                                transition: 'width 0.3s ease'
                            }}
                        />
                    </div>
                </div>
            )}

            {/* Carte OpenLayers - Gérée par le MapService partagé */}
            <div className='batch-map-container' style={{ 
                height: '120px', 
                border: '1px solid var(--theia-panel-border)', 
                borderRadius: '4px',
                background: 'var(--theia-editor-background)',
                overflow: 'hidden'
            }}>
                <div style={{ 
                    padding: '12px', 
                    background: 'var(--theia-editor-background)',
                    fontSize: '13px',
                    fontWeight: 500,
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center'
                }}>
                    <span>🗺️ Carte des géocaches</span>
                    <span style={{ fontSize: '11px', opacity: 0.7 }}>
                        {config.geocaches.length} géocache(s) • {state.results.filter(r => r.coordinates).length} coordonnée(s) détectée(s)
                    </span>
                </div>
                <div style={{ 
                    padding: '16px',
                    textAlign: 'center',
                    fontSize: '12px',
                    opacity: 0.8,
                    background: 'linear-gradient(135deg, var(--theia-layout-background) 0%, var(--theia-editor-background) 100%)'
                }}>
                    <div style={{ marginBottom: '8px' }}>
                        📍 <strong>Carte gérée par le Gestionnaire de Carte</strong>
                    </div>
                    <div style={{ fontSize: '11px', lineHeight: '1.4' }}>
                        Les géocaches sélectionnées sont affichées dans la carte batch dédiée, ouverte automatiquement.<br/>
                        Les coordonnées découvertes apparaissent en temps réel sur la carte.
                    </div>
                </div>
            </div>

            {/* Liste des géocaches et résultats - TOUJOURS VISIBLE */}
            <div className='batch-geocaches-list' style={{ 
                flex: 1, 
                overflow: 'auto', 
                border: '1px solid var(--theia-panel-border)', 
                borderRadius: '4px',
                minHeight: '300px',
                display: 'flex',
                flexDirection: 'column'
            }}>
                <div style={{ padding: '12px', borderBottom: '1px solid var(--theia-panel-border)', background: 'var(--theia-editor-background)', display: 'flex', flexDirection: 'column', gap: '8px' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                        <h4 style={{ margin: 0 }}>📋 Géocaches ({config.geocaches.length})</h4>
                        <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                            {!state.isExecuting && retryableResults.length > 0 && (
                                <button
                                    className='theia-button secondary'
                                    onClick={handleRetryErrors}
                                    style={{ fontSize: '0.85em', padding: '4px 8px' }}
                                >
                                    🔁 Relancer les erreurs ({retryableResults.length})
                                </button>
                            )}
                            <button
                                className='theia-button secondary'
                                onClick={handleExportResults}
                                disabled={!state.results.some(r => r.status === 'completed' || r.status === 'error')}
                                style={{ fontSize: '0.85em', padding: '4px 8px' }}
                            >
                                ⬇️ Exporter
                            </button>
                            {state.results.some(r => r.coordinates) && (
                                <>
                                    <button
                                        className='theia-button secondary'
                                        onClick={handleApplyAllDetectedCoordinates}
                                        style={{ fontSize: '0.85em', padding: '4px 8px' }}
                                    >
                                        ✅ Utiliser toutes les coordonnées trouvées
                                    </button>
                                    <button
                                        className='theia-button secondary'
                                        onClick={handleCreateAllWaypointsFromDetectedCoordinates}
                                        style={{ fontSize: '0.85em', padding: '4px 8px' }}
                                    >
                                        🧭 Créer tous les waypoints
                                    </button>
                                </>
                            )}
                        </div>
                    </div>
                    <div style={{ display: 'flex', gap: '6px', alignItems: 'center', flexWrap: 'wrap' }}>
                        <span style={{ fontSize: '12px', opacity: 0.75 }}>Filtrer :</span>
                        <button
                            className={resultFilter === 'all' ? 'theia-button primary' : 'theia-button secondary'}
                            onClick={() => setResultFilter('all')}
                            style={{ fontSize: '0.8em', padding: '2px 7px' }}
                        >
                            Tous
                        </button>
                        <button
                            className={resultFilter === 'coordinates' ? 'theia-button primary' : 'theia-button secondary'}
                            onClick={() => setResultFilter('coordinates')}
                            style={{ fontSize: '0.8em', padding: '2px 7px' }}
                        >
                            📍 Coordonnées
                        </button>
                        <button
                            className={resultFilter === 'errors' ? 'theia-button primary' : 'theia-button secondary'}
                            onClick={() => setResultFilter('errors')}
                            style={{ fontSize: '0.8em', padding: '2px 7px' }}
                        >
                            ⚠️ Erreurs
                        </button>
                    </div>
                </div>
                <div style={{ flex: 1, overflow: 'auto' }}>
                    {filteredResults.map((result) => {
                        const originalGeocache = originalGeocacheById.get(result.geocacheId);
                        const originalCoordsRaw = originalGeocache?.original_coordinates_raw
                            || originalGeocache?.coordinates?.coordinates_raw;

                        return (
                            <BatchResultRow
                                key={result.geocacheId}
                                result={result}
                                originalCoordsRaw={originalCoordsRaw}
                                pluginName={state.plugin}
                                onOpenGeocache={openGeocachePage}
                                onCreateWaypoint={createWaypointFromBatchResult}
                                onApplyCoordinates={applyDetectedCoordinatesAsCorrected}
                            />
                        );
                    })}
                </div>
            </div>

        </div>
    );
};
