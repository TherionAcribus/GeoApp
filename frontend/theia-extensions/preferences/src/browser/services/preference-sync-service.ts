import { injectable, inject } from '@theia/core/shared/inversify';
import { MessageService } from '@theia/core';
import { PreferenceService, PreferenceChange } from '@theia/core/lib/common/preferences/preference-service';
import { PreferenceScope } from '@theia/core/lib/common/preferences/preference-scope';
import { FrontendApplicationContribution } from '@theia/core/lib/browser';

import { GeoPreferenceStore } from '../geo-preference-store';
import { PreferencesApiClient } from './preferences-api-client';
import { GeoPreferenceDefinition } from '../geo-preferences-schema';

/**
 * Intention de synchronisation en attente pour une clé : `set` repousse la valeur
 * courante, `reset` demande la suppression de la ligne `AppConfig` (DELETE).
 */
type PendingSyncIntent = 'set' | 'reset';
type PendingSyncMap = Record<string, PendingSyncIntent>;

@injectable()
export class PreferenceSyncService implements FrontendApplicationContribution {

    private static readonly PREFERENCE_SET_TIMEOUT_MS = 5000;
    /** Clé localStorage de la file d'attente des écritures à rejouer vers Flask. */
    private static readonly PENDING_SYNC_STORAGE_KEY = 'geoApp.preferences.pendingSync.v1';

    /**
     * Valeurs que le pull vient d'appliquer, par clé. Sert à reconnaître l'écho de
     * nos propres écritures dans `onPreferenceChanged` sans masquer les vraies
     * modifications utilisateur : une entrée n'est consommée que lorsque la valeur
     * courante diverge de celle enregistrée (vraie modification).
     */
    private readonly remoteAppliedValues = new Map<string, unknown>();
    /**
     * Clés modifiées par l'utilisateur (vraie modification, pas un écho) depuis le
     * dernier pull. La boucle d'application du pull peut être longue et travaille sur
     * un snapshot potentiellement périmé : une clé présente ici a une version locale
     * plus récente que celle du snapshot — elle prime, le pull ne doit pas l'écraser.
     * L'ensemble est vidé à la fin de chaque pull.
     */
    private readonly userEditedKeys = new Set<string>();
    /** Vrai dès qu'un pull backend a abouti (démarrage, rattrapage périodique ou événementiel). */
    private initialPullCompleted = false;
    /** Passe flush+pull en cours (initialisation ou rattrapage) : jamais deux en parallèle. */
    private syncPassInFlight: Promise<void> | undefined;
    /** Minuteur du rattrapage périodique activé après épuisement de la boucle de démarrage. */
    private catchUpTimer: ReturnType<typeof setTimeout> | undefined;
    private initializationTask: Promise<void> | undefined;
    private initializationScheduled = false;
    private readonly backendDefinitions: Map<string, GeoPreferenceDefinition>;
    private readonly sensitiveKeys: Set<string>;

    /** Anti-spam : on n'affiche pas deux fois la même erreur de sync en moins de 5 s. */
    private lastSyncErrorAt = 0;

    constructor(
        @inject(PreferenceService) private readonly preferenceService: PreferenceService,
        @inject(GeoPreferenceStore) private readonly store: GeoPreferenceStore,
        @inject(PreferencesApiClient) private readonly apiClient: PreferencesApiClient,
        @inject(MessageService) private readonly messageService: MessageService
    ) {
        this.backendDefinitions = new Map(
            this.store.definitions
                .filter(entry => entry.definition['x-targets']?.includes('backend'))
                .map(entry => [entry.key, entry.definition])
        );
        this.sensitiveKeys = new Set(
            this.store.definitions
                .filter(entry => entry.definition['x-sensitive'])
                .map(entry => entry.key)
        );
        this.preferenceService.onPreferenceChanged((event: PreferenceChange) => this.onPreferenceChanged(event));
    }

    async initialize(): Promise<void> {
        this.scheduleInitialization();
    }

    onStart(): void {
        this.apiClient.setBaseUrl(String(this.preferenceService.get('geoApp.backend.apiBaseUrl', 'http://localhost:8000')));
        this.scheduleInitialization();
    }

    /** Délais de retry quand le backend n'est pas encore joignable (~2 min au total). */
    private static readonly BACKEND_RETRY_DELAYS_MS = [2000, 4000, 8000, 16000, 30000, 30000, 30000];

    /**
     * Propriétés d'instance (et non constantes) pour que les tests puissent réduire
     * les délais sans attendre les temporisations réelles.
     */
    protected backendRetryDelaysMs: readonly number[] = PreferenceSyncService.BACKEND_RETRY_DELAYS_MS;
    /** Délai entre deux passes du rattrapage périodique (après épuisement de la boucle de démarrage). */
    protected catchUpRetryDelayMs = 60000;

    private async doInitialize(): Promise<void> {
        for (const delayMs of [0, ...this.backendRetryDelaysMs]) {
            if (delayMs > 0) {
                await new Promise(resolve => setTimeout(resolve, delayMs));
            }
            this.apiClient.setBaseUrl(String(this.preferenceService.get('geoApp.backend.apiBaseUrl', 'http://localhost:8000')));

            const outcome = await this.runFlushAndPullOnce();
            if (outcome !== 'unreachable') {
                return;
            }
            console.warn(`[GeoPreferences] Backend injoignable, nouvel essai dans ${Math.max(delayMs, 2000) / 1000}s...`);
        }
        // La fenêtre de démarrage est épuisée sans que le backend ait répondu : au lieu
        // d'abandonner jusqu'au prochain redémarrage, un rattrapage périodique retente
        // une passe flush+pull jusqu'au premier pull abouti.
        console.warn('[GeoPreferences] Backend toujours injoignable après les essais initiaux, rattrapage périodique activé.');
        this.startCatchUpTimer();
    }

    /**
     * Une passe unique flush+pull. Les clés en attente sont lues AVANT le flush pour
     * être exclues du pull : les écritures faites backend arrêté sont rejouées avant
     * le pull, Theia est la source de vérité et Flask ne l'emporte que sur les valeurs
     * qu'il a réellement stockées et qui ne sont pas en attente d'envoi.
     */
    private async runFlushAndPullOnce(): Promise<'ok' | 'unreachable' | 'error'> {
        const pendingKeys = new Set(Object.keys(this.loadPendingSync()));
        const flushOutcome = await this.flushPendingSync();
        if (flushOutcome === 'unreachable') {
            return 'unreachable';
        }

        const pullOutcome = await this.pullFromBackend(pendingKeys);
        if (pullOutcome === 'unreachable') {
            return 'unreachable';
        }
        return flushOutcome === 'error' || pullOutcome === 'error' ? 'error' : 'ok';
    }

    /**
     * Exclusion mutuelle des passes flush+pull : si une passe est déjà en cours
     * (initialisation ou rattrapage), la demande est ignorée — la passe en cours
     * suffit, elle relit la file au moment du flush. Retourne `undefined` dans ce cas.
     */
    private runGuardedSyncPass(pass: () => Promise<void>): Promise<void> | undefined {
        if (this.syncPassInFlight) {
            return undefined;
        }
        const promise = (async () => {
            try {
                await pass();
            } catch (error) {
                console.error('[GeoPreferences] Erreur pendant une passe de synchronisation backend', error);
            } finally {
                this.syncPassInFlight = undefined;
            }
        })();
        this.syncPassInFlight = promise;
        return promise;
    }

    /**
     * Minuteur de rattrapage après épuisement de la boucle de démarrage : une passe
     * flush+pull par intervalle jusqu'au premier pull abouti. Le minuteur est « unref »
     * sous Node (hors navigateur) et de toute façon nettoyé à la première réussite.
     */
    private startCatchUpTimer(): void {
        if (this.catchUpTimer !== undefined || this.initialPullCompleted) {
            return;
        }
        const tick = (): void => {
            if (this.initialPullCompleted) {
                this.stopCatchUpTimer();
                return;
            }
            // Passe silencieuse : pas de toast, les erreurs restent en console.
            this.triggerCatchUpPass();
            this.catchUpTimer = setTimeout(tick, this.catchUpRetryDelayMs);
            this.unrefTimer(this.catchUpTimer);
        };
        this.catchUpTimer = setTimeout(tick, this.catchUpRetryDelayMs);
        this.unrefTimer(this.catchUpTimer);
    }

    private stopCatchUpTimer(): void {
        if (this.catchUpTimer !== undefined) {
            clearTimeout(this.catchUpTimer);
            this.catchUpTimer = undefined;
        }
    }

    /** Node expose `unref()` sur les minuteurs ; dans le navigateur le handle est un simple nombre. */
    private unrefTimer(timer: unknown): void {
        if (timer !== null && typeof timer === 'object' && typeof (timer as { unref?: unknown }).unref === 'function') {
            (timer as { unref: () => void }).unref();
        }
    }

    /**
     * Rattrapage silencieux en arrière-plan : une passe unique flush+pull, utile quand
     * le backend redevient joignable après la fenêtre de démarrage. Ignorée s'il n'y a
     * rien à rattraper (pull initial déjà abouti et file vide) — l'exclusion mutuelle
     * des passes est assurée par `runGuardedSyncPass`.
     */
    private triggerCatchUpPass(): void {
        if (this.initialPullCompleted && Object.keys(this.loadPendingSync()).length === 0) {
            return;
        }
        this.runGuardedSyncPass(async () => {
            this.apiClient.setBaseUrl(String(this.preferenceService.get('geoApp.backend.apiBaseUrl', 'http://localhost:8000')));
            await this.runFlushAndPullOnce();
        });
    }

    /** Premier pull abouti (le backend a répondu) : arrête le rattrapage périodique s'il tourne. */
    private markInitialPullCompleted(): void {
        this.initialPullCompleted = true;
        this.stopCatchUpTimer();
    }

    private scheduleInitialization(): void {
        if (this.initializationScheduled || this.initializationTask) {
            return;
        }

        this.initializationScheduled = true;
        this.scheduleBackgroundTask(() => {
            this.initializationScheduled = false;
            if (this.initializationTask) {
                return;
            }
            // L'initialisation passe par le même garde-fou que les rattrapages : aucune
            // passe flush+pull ne peut démarrer tant qu'elle tourne (y compris pendant
            // ses temporisations de retry).
            const started = this.runGuardedSyncPass(() => this.doInitialize());
            if (started) {
                this.initializationTask = started;
            } else {
                // Race quasi impossible : une passe de rattrapage aurait démarré avant
                // l'initialisation. On réessaie une fois la passe en cours terminée.
                setTimeout(() => this.scheduleInitialization(), 2000);
            }
        });
    }

    private scheduleBackgroundTask(task: () => void): void {
        if (typeof window !== 'undefined' && typeof (window as Window & { requestIdleCallback?: (callback: () => void, options?: { timeout: number }) => void }).requestIdleCallback === 'function') {
            (window as Window & { requestIdleCallback: (callback: () => void, options?: { timeout: number }) => void })
                .requestIdleCallback(() => task(), { timeout: 2000 });
            return;
        }

        setTimeout(task, 0);
    }

    /**
     * Rejoue vers Flask les écritures en attente : un seul PATCH pour les `set`
     * (les valeurs sont relues au moment de l'envoi — la dernière écriture gagne),
     * puis un DELETE par `reset`. Le PATCH est atomique côté backend : s'il est
     * refusé (réponse HTTP), chaque clé est retentée unitairement pour ne pas
     * laisser une clé invalide bloquer indéfiniment les autres. Les clés sortent
     * de la file dès qu'elles sont acceptées ou définitivement rejetées (4xx) ;
     * seules les erreurs réseau et 5xx les y conservent.
     */
    private async flushPendingSync(): Promise<'ok' | 'unreachable' | 'error'> {
        const pending = this.loadPendingSync();
        const keys = Object.keys(pending);
        if (keys.length === 0) {
            return 'ok';
        }

        const sets: Record<string, unknown> = {};
        const resets: string[] = [];
        for (const key of keys) {
            if (pending[key] === 'reset') {
                resets.push(key);
            } else {
                sets[key] = this.getCurrentValue(key);
            }
        }

        const rejectedKeys: string[] = [];
        let hasTransitoryFailure = false;

        const setKeys = Object.keys(sets);
        let fallbackToUnitarySets = false;
        if (setKeys.length > 0) {
            try {
                await this.apiClient.updateBulk(sets);
                for (const key of setKeys) {
                    this.dequeuePendingSync(key);
                }
            } catch (error) {
                if (this.isBackendUnreachable(error)) {
                    return 'unreachable';
                }
                // Le lot a été refusé sans rien écrire (PATCH atomique) : repli
                // sur des PUT unitaires pour isoler la ou les clés rejetées.
                fallbackToUnitarySets = true;
            }
        }

        if (fallbackToUnitarySets) {
            for (const key of setKeys) {
                const outcome = await this.sendPendingKey(key, 'set', () => this.apiClient.update(key, this.getCurrentValue(key)), rejectedKeys);
                if (outcome === 'unreachable') {
                    this.notifyRejectedKeys(rejectedKeys);
                    return 'unreachable';
                }
                if (outcome === 'kept') {
                    hasTransitoryFailure = true;
                }
            }
        }

        for (const key of resets) {
            const outcome = await this.sendPendingKey(key, 'reset', () => this.apiClient.reset(key), rejectedKeys);
            if (outcome === 'unreachable') {
                this.notifyRejectedKeys(rejectedKeys);
                return 'unreachable';
            }
            if (outcome === 'kept') {
                hasTransitoryFailure = true;
            }
        }

        this.notifyRejectedKeys(rejectedKeys);
        if (hasTransitoryFailure) {
            console.error('[GeoPreferences] Certaines préférences en attente n\'ont pas pu être synchronisées (erreur backend transitoire).');
            return 'error';
        }
        console.info(`[GeoPreferences] ${keys.length} préférence(s) en attente synchronisée(s) vers le backend.`);
        return 'ok';
    }

    /**
     * Envoie unitaire d'une clé de la file lors du flush. La clé sort de la file
     * dès que l'objectif est atteint ou définitivement impossible (4xx) ; elle y
     * reste sur erreur possiblement transitoire (5xx) ou réseau.
     */
    private async sendPendingKey(
        key: string,
        intent: PendingSyncIntent,
        send: () => Promise<unknown>,
        rejectedKeys: string[]
    ): Promise<'removed' | 'kept' | 'unreachable'> {
        try {
            await send();
            this.dequeuePendingSync(key);
            return 'removed';
        } catch (error) {
            if (this.isBackendUnreachable(error)) {
                return 'unreachable';
            }
            const response = (error as { response?: { status?: number; data?: { message?: string } } })?.response;
            const status = response?.status;
            if (status !== undefined && status >= 400 && status < 500) {
                // Un reset 404 signifie que la clé n'existe déjà plus côté backend :
                // l'objectif est atteint, ce n'est pas un rejet à signaler.
                if (!(intent === 'reset' && status === 404)) {
                    const backendMessage = response?.data?.message;
                    console.warn(
                        `[GeoPreferences] Préférence « ${key} » définitivement refusée par le backend (HTTP ${status})`
                        + (backendMessage ? ` : ${backendMessage}` : '')
                    );
                    rejectedKeys.push(key);
                }
                this.dequeuePendingSync(key);
                return 'removed';
            }
            // 5xx ou erreur inclassable : possiblement transitoire, la clé reste en file.
            return 'kept';
        }
    }

    /** Un seul toast récapitulatif pour les clés définitivement rejetées par le backend. */
    private notifyRejectedKeys(rejectedKeys: string[]): void {
        if (rejectedKeys.length === 0) {
            return;
        }
        const labels = rejectedKeys.map(key => this.store.getDefinition(key)?.['x-ui']?.label ?? key);
        this.messageService.warn(
            'Certaines préférences n\'ont pas pu être synchronisées car elles ont été refusées par le backend : '
            + labels.map(label => `« ${label} »`).join(', ')
            + '. Elles restent appliquées localement mais ne seront plus renvoyées.'
        );
    }

    private async pullFromBackend(excludedKeys: Set<string>): Promise<'ok' | 'unreachable' | 'error'> {
        let preferences: Record<string, unknown>;
        let storedKeys: Set<string>;
        try {
            const response = await this.apiClient.fetchAll();
            preferences = response.preferences ?? {};
            // Backend plus ancien sans `storedKeys` : repli sur l'ensemble des clés listées.
            storedKeys = new Set(response.storedKeys ?? Object.keys(preferences));
        } catch (error) {
            if (this.isBackendUnreachable(error)) {
                return 'unreachable';
            }
            console.error('[GeoPreferences] Could not fetch backend preferences', error);
            // Le backend a répondu (erreur HTTP non-réseau) : il est joignable,
            // le rattrapage périodique n'a plus lieu de tourner.
            this.markInitialPullCompleted();
            return 'error';
        }
        try {
            for (const [key, value] of Object.entries(preferences)) {
                if (!key.startsWith('geoApp.')) {
                    continue;
                }
                if (!this.backendDefinitions.has(key)) {
                    continue;
                }
                // Les clés sensibles sont masquées côté backend : les appliquer
                // écraserait le secret local par `null`. Theia les pousse, ne les lit jamais.
                if (this.sensitiveKeys.has(key)) {
                    continue;
                }
                // Les clés qui venaient d'être rejouées vers Flask ne sont pas ré-appliquées.
                if (excludedKeys.has(key)) {
                    continue;
                }
                // Une clé jamais stockée par Flask ne renvoie que son défaut de schéma :
                // elle ne doit pas écraser une valeur locale saisie dans settings.json.
                if (!storedKeys.has(key)) {
                    continue;
                }
                // Modifiée par l'utilisateur depuis le snapshot (avant ou pendant cette
                // boucle) : sa version locale est plus récente que celle du pull et prime.
                // La clé n'est pas écrasée et aucune entrée `remoteAppliedValues` n'est
                // créée pour elle — rien ne masque donc ses événements ultérieurs.
                if (this.userEditedKeys.has(key)) {
                    continue;
                }
                if (this.areValuesEqual(this.getCurrentValue(key), value)) {
                    continue;
                }
                try {
                    // Enregistrée AVANT le set : l'événement de changement peut partir
                    // pendant l'await. L'entrée reste en place ensuite — elle reconnaît
                    // l'écho de ce pull et n'est consommée que par une vraie modification.
                    this.remoteAppliedValues.set(key, value);
                    await this.withTimeout(
                        this.preferenceService.set(key, value, PreferenceScope.User),
                        PreferenceSyncService.PREFERENCE_SET_TIMEOUT_MS,
                        `Applying remote preference ${key}`
                    );
                } catch (error) {
                    console.error(`[GeoPreferences] Failed to apply ${key}`, error);
                }
            }
        } catch (error) {
            console.error('[GeoPreferences] Could not apply backend preferences', error);
            this.markInitialPullCompleted();
            return 'error';
        } finally {
            // Les éditions utilisateur ont fait leur office pour CE pull : les pulls
            // suivants repartent d'un snapshot frais (qui contient déjà ces valeurs si
            // les PUT ont réussi ; sinon les clés sont dans la file `pendingSync`, déjà
            // exclues du pull par `excludedKeys`).
            this.userEditedKeys.clear();
            this.apiClient.setBaseUrl(String(this.preferenceService.get('geoApp.backend.apiBaseUrl', 'http://localhost:8000')));
        }
        this.markInitialPullCompleted();
        return 'ok';
    }

    /** Erreur réseau axios (pas de réponse HTTP) : le backend n'est pas joignable. */
    private isBackendUnreachable(error: unknown): boolean {
        return !!error && typeof error === 'object'
            && (error as { isAxiosError?: boolean }).isAxiosError === true
            && (error as { response?: unknown }).response === undefined;
    }

    private async onPreferenceChanged(event: PreferenceChange): Promise<void> {
        if (!event.preferenceName?.startsWith('geoApp.')) {
            return;
        }

        const key = event.preferenceName;
        if (key === 'geoApp.backend.apiBaseUrl') {
            this.apiClient.setBaseUrl(String(this.getCurrentValue(key) || 'http://localhost:8000'));
            return;
        }

        if (!this.backendDefinitions.has(key)) {
            return;
        }

        // Écho de notre propre pull (ou réécriture d'une valeur déjà connue du backend) :
        // la valeur courante est identique à celle enregistrée — ignorer l'événement.
        // L'entrée n'est PAS supprimée ici : elle doit reconnaître d'éventuels échos
        // redélivrés. En revanche une valeur différente est une vraie modification :
        // l'entrée est alors consommée, sinon elle masquerait plus tard une réécriture
        // de cette même valeur alors que le backend aurait entre-temps reçu autre chose.
        if (this.remoteAppliedValues.has(key)) {
            if (this.areValuesEqual(this.getCurrentValue(key), this.remoteAppliedValues.get(key))) {
                return;
            }
            this.remoteAppliedValues.delete(key);
        }

        // Vraie modification utilisateur (ce n'est pas un écho) : la clé est marquée —
        // que l'envoi réussisse ou échoue ensuite — pour qu'un pull éventuellement en
        // cours, qui travaille sur un snapshot antérieur à cette modification, ne
        // l'écrase pas en appliquant la valeur périmée.
        this.userEditedKeys.add(key);

        // `set(key, undefined)` retire la clé du scope utilisateur : l'intention est alors
        // un `reset` (DELETE côté Flask), pas un `set` de la valeur par défaut.
        const intent: PendingSyncIntent = this.preferenceService.inspect(key)?.globalValue !== undefined ? 'set' : 'reset';

        try {
            if (intent === 'set') {
                await this.apiClient.update(key, this.getCurrentValue(key));
            } else {
                await this.apiClient.reset(key);
            }
            this.dequeuePendingSync(key);
            // L'envoi direct a réussi : le backend est visiblement joignable. S'il reste
            // des écritures en file ou si le pull initial n'a jamais abouti (backend
            // arrivé après la fenêtre de démarrage), en profiter pour rattraper en
            // arrière-plan une passe flush+pull — silencieuse, sans toast.
            if (!this.initialPullCompleted || Object.keys(this.loadPendingSync()).length > 0) {
                this.triggerCatchUpPass();
            }
        } catch (error) {
            console.error(`[GeoPreferences] Failed to synchronize ${key}`, error);
            if (this.isBackendUnreachable(error)) {
                this.enqueuePendingSync(key, intent);
            }
            this.notifySyncError(key, error);
        }
    }

    private notifySyncError(preferenceName: string, error: unknown): void {
        const now = Date.now();
        if (now - this.lastSyncErrorAt < 5000) {
            return;
        }
        this.lastSyncErrorAt = now;

        const label = this.store.getDefinition(preferenceName)?.['x-ui']?.label ?? preferenceName;
        const backendMessage = (error as { response?: { status?: number; data?: { message?: string } } })?.response?.data?.message;
        if (backendMessage) {
            this.messageService.error(`Valeur refusée par le backend pour « ${label} » : ${backendMessage}`);
            return;
        }
        this.messageService.error(
            `Impossible d'enregistrer la préférence « ${label} » côté backend Flask. `
            + 'La valeur reste appliquée localement et sera envoyée au backend dès qu\'il sera joignable.'
        );
    }

    // ── File d'attente des écritures échouées (persistée en localStorage) ──────

    private loadPendingSync(): PendingSyncMap {
        try {
            if (typeof window === 'undefined' || !window.localStorage) {
                return {};
            }
            const raw = window.localStorage.getItem(PreferenceSyncService.PENDING_SYNC_STORAGE_KEY);
            if (!raw) {
                return {};
            }
            const parsed = JSON.parse(raw) as Record<string, unknown>;
            if (!parsed || typeof parsed !== 'object') {
                return {};
            }
            const result: PendingSyncMap = {};
            for (const [key, intent] of Object.entries(parsed)) {
                if (intent === 'set' || intent === 'reset') {
                    result[key] = intent;
                }
            }
            return result;
        } catch {
            return {};
        }
    }

    private savePendingSync(pending: PendingSyncMap): void {
        try {
            if (typeof window === 'undefined' || !window.localStorage) {
                return;
            }
            if (Object.keys(pending).length === 0) {
                window.localStorage.removeItem(PreferenceSyncService.PENDING_SYNC_STORAGE_KEY);
            } else {
                window.localStorage.setItem(PreferenceSyncService.PENDING_SYNC_STORAGE_KEY, JSON.stringify(pending));
            }
        } catch {
            // localStorage indisponible ou plein : la file reste seulement en mémoire.
        }
    }

    private enqueuePendingSync(key: string, intent: PendingSyncIntent): void {
        const pending = this.loadPendingSync();
        pending[key] = intent;
        this.savePendingSync(pending);
    }

    private dequeuePendingSync(key: string): void {
        const pending = this.loadPendingSync();
        if (key in pending) {
            delete pending[key];
            this.savePendingSync(pending);
        }
    }

    private getCurrentValue(preferenceName: string): unknown {
        const definition = this.store.getDefinition(preferenceName);
        const defaultValue = definition && 'default' in definition ? definition.default : undefined;
        return this.preferenceService.get(preferenceName, defaultValue);
    }

    private areValuesEqual(left: unknown, right: unknown): boolean {
        if (left === right) {
            return true;
        }
        if (typeof left !== 'object' || left === null || typeof right !== 'object' || right === null) {
            return false;
        }
        try {
            return JSON.stringify(left) === JSON.stringify(right);
        } catch {
            return false;
        }
    }

    private async withTimeout<T>(promise: Promise<T>, timeoutMs: number, description: string): Promise<T> {
        let timer: number | undefined;
        try {
            return await Promise.race([
                promise,
                new Promise<never>((_, reject) => {
                    timer = window.setTimeout(() => {
                        reject(new Error(`${description} exceeded ${timeoutMs} ms`));
                    }, timeoutMs);
                })
            ]);
        } finally {
            if (timer !== undefined) {
                window.clearTimeout(timer);
            }
        }
    }
}
