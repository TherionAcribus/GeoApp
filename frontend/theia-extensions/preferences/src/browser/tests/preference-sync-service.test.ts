/**
 * Tests de la réconciliation de la synchronisation backend : file d'attente des
 * écritures faites backend arrêté, `storedKeys`, clés sensibles ignorées au pull
 * et réinitialisation propagée en `DELETE`.
 *
 * Exécution : yarn test:geoapp (ts-node).
 */

import * as assert from 'assert/strict';
import { PreferenceSyncService } from '../services/preference-sync-service';
import { GeoPreferenceDefinition } from '../geo-preferences-schema';

// ── Fenêtre minimale : localStorage (file d'attente) + timers (withTimeout) ──

class FakeStorage implements Storage {
    private readonly data = new Map<string, string>();
    get length(): number { return this.data.size; }
    clear(): void { this.data.clear(); }
    getItem(key: string): string | null { return this.data.has(key) ? this.data.get(key)! : null; }
    key(index: number): string | null { return Array.from(this.data.keys())[index] ?? null; }
    removeItem(key: string): void { this.data.delete(key); }
    setItem(key: string, value: string): void { this.data.set(key, String(value)); }
}

const storage = new FakeStorage();
(globalThis as unknown as { window: unknown }).window = {
    localStorage: storage,
    setTimeout,
    clearTimeout,
    requestAnimationFrame: (cb: () => void) => setTimeout(cb, 0),
    cancelAnimationFrame: clearTimeout,
};

const PENDING_KEY = 'geoApp.preferences.pendingSync.v1';
const BACKEND_A = 'geoApp.fake.backendA';
const BACKEND_B = 'geoApp.fake.backendB';
const SENSITIVE = 'geoApp.fake.sensitive';
const FRONTEND_ONLY = 'geoApp.fake.frontOnly';

const definitions = [
    { key: BACKEND_A, definition: { type: 'string', default: 'defA', 'x-targets': ['frontend', 'backend'], 'x-ui': { label: 'A', section: 'S' } } },
    { key: BACKEND_B, definition: { type: 'string', default: 'defB', 'x-targets': ['frontend', 'backend'], 'x-ui': { label: 'B', section: 'S' } } },
    { key: SENSITIVE, definition: { type: 'string', default: '', 'x-targets': ['frontend', 'backend'], 'x-sensitive': true, 'x-ui': { label: 'Secret', section: 'S' } } },
    { key: FRONTEND_ONLY, definition: { type: 'string', default: 'front', 'x-targets': ['frontend'], 'x-ui': { label: 'F', section: 'S' } } },
] as Array<{ key: string; definition: GeoPreferenceDefinition }>;

const axiosUnreachable = (): { isAxiosError: boolean; response: undefined } => ({ isAxiosError: true, response: undefined });

function makeService(): {
    service: PreferenceSyncService;
    api: {
        calls: string[];
        lastBulk: Record<string, unknown> | undefined;
        unreachable: boolean;
        bulkError: unknown;
        putErrors: Map<string, unknown>;
        deleteErrors: Map<string, unknown>;
        putValues: Map<string, unknown>;
        fetchCount: number;
        fetchResponse: { preferences: Record<string, unknown>; storedKeys?: string[]; sensitiveKeys?: string[] };
        setBaseUrl(): void;
        fetchAll(): Promise<{ preferences: Record<string, unknown>; storedKeys?: string[] }>;
        update(key: string, value: unknown): Promise<void>;
        updateBulk(values: Record<string, unknown>): Promise<void>;
        reset(key: string): Promise<void>;
    };
    values: Map<string, unknown>;
    inspected: Map<string, unknown>;
    applied: Array<[string, unknown]>;
    messages: string[];
    warns: string[];
    fire(preferenceName: string): Promise<void>;
    userSet(key: string, value: unknown): Promise<void>;
    settle(): Promise<void>;
} {
    const values = new Map<string, unknown>();
    const inspected = new Map<string, unknown>();
    const applied: Array<[string, unknown]> = [];
    const messages: string[] = [];
    const warns: string[] = [];
    // Promesses des événements émis par le mock `set` : en vrai, PreferenceService
    // rediffuse chaque écriture aux auditeurs — le mock reproduit ce comportement.
    const eventPromises: Array<Promise<unknown>> = [];
    let listener: ((event: { preferenceName: string }) => unknown) | undefined;

    const preferenceService = {
        get: (key: string, defaultValue: unknown) => values.has(key) ? values.get(key) : defaultValue,
        set: (key: string, value: unknown) => {
            values.set(key, value);
            applied.push([key, value]);
            if (listener) {
                eventPromises.push(Promise.resolve(listener({ preferenceName: key })));
            }
            return Promise.resolve();
        },
        inspect: (key: string) => ({ globalValue: inspected.get(key) }),
        onPreferenceChanged: (callback: (event: { preferenceName: string }) => void) => {
            listener = callback;
            return { dispose(): void { /* noop */ } };
        },
    };

    const store = {
        definitions,
        getDefinition: (key: string) => definitions.find(entry => entry.key === key)?.definition,
    };

    const api = {
        calls: [] as string[],
        lastBulk: undefined as Record<string, unknown> | undefined,
        unreachable: false,
        bulkError: undefined as unknown,
        putErrors: new Map<string, unknown>(),
        deleteErrors: new Map<string, unknown>(),
        putValues: new Map<string, unknown>(),
        fetchCount: 0,
        fetchResponse: { preferences: {} as Record<string, unknown>, storedKeys: [] as string[] },
        setBaseUrl(): void { /* noop */ },
        async fetchAll() {
            this.fetchCount += 1;
            if (this.unreachable) {
                throw axiosUnreachable();
            }
            return this.fetchResponse;
        },
        async update(key: string, value: unknown) {
            this.calls.push(`put:${key}`);
            this.putValues.set(key, value);
            if (this.unreachable) {
                throw axiosUnreachable();
            }
            if (this.putErrors.has(key)) {
                throw this.putErrors.get(key);
            }
        },
        async updateBulk(bulk: Record<string, unknown>) {
            this.calls.push(`patch:${Object.keys(bulk).join(',')}`);
            this.lastBulk = bulk;
            if (this.unreachable) {
                throw axiosUnreachable();
            }
            if (this.bulkError !== undefined) {
                throw this.bulkError;
            }
        },
        async reset(key: string) {
            this.calls.push(`delete:${key}`);
            if (this.unreachable) {
                throw axiosUnreachable();
            }
            if (this.deleteErrors.has(key)) {
                throw this.deleteErrors.get(key);
            }
        },
    };

    const messageService = {
        error: (message: string) => { messages.push(message); },
        warn: (message: string) => { warns.push(message); }
    };

    const service = new PreferenceSyncService(
        preferenceService as never,
        store as never,
        api as never,
        messageService as never
    );

    /** Vide les promesses d'événements en cascade (un traitement peut en émettre d'autres). */
    const flushEvents = async (): Promise<void> => {
        while (eventPromises.length > 0) {
            const batch = eventPromises.splice(0, eventPromises.length);
            await Promise.all(batch);
        }
    };

    /** Service tel que vu de l'extérieur pour atteindre les internes de synchronisation. */
    const internals = service as unknown as { syncPassInFlight?: Promise<void> };

    /**
     * Attend la fin de toute l'activité en cascade : événements émis par le mock `set`
     * et passe flush+pull de rattrapage éventuellement déclenchée en arrière-plan.
     */
    const settle = async (): Promise<void> => {
        for (let round = 0; round < 20; round++) {
            await flushEvents();
            const inFlight = internals.syncPassInFlight;
            if (!inFlight) {
                await flushEvents();
                return;
            }
            await inFlight;
        }
    };

    return {
        service,
        api,
        values,
        inspected,
        applied,
        messages,
        warns,
        fire: preferenceName => Promise.resolve(listener!({ preferenceName }) as unknown as void),
        // Modification « utilisateur » : inspect + écriture (qui rediffuse l'événement, comme en vrai).
        userSet: async (key, value) => {
            inspected.set(key, value);
            await preferenceService.set(key, value);
            await flushEvents();
        },
        settle
    };
}

/** Erreur axios avec réponse HTTP (statut + message backend éventuel). */
function axiosHttpError(status: number, message?: string): { isAxiosError: boolean; response: { status: number; data: { message?: string } } } {
    return { isAxiosError: true, response: { status, data: message ? { message } : {} } };
}

function setPendingSync(entries: Record<string, string>): void {
    storage.setItem(PENDING_KEY, JSON.stringify(entries));
}

function pendingSync(): Record<string, string> {
    const raw = storage.getItem(PENDING_KEY);
    return raw ? JSON.parse(raw) as Record<string, string> : {};
}

/** Attend qu'une condition devienne vraie (sonde toutes les 5 ms). */
async function waitUntil(condition: () => boolean, timeoutMs: number, description: string): Promise<void> {
    const start = Date.now();
    while (!condition()) {
        if (Date.now() - start > timeoutMs) {
            throw new Error(`waitUntil: délai dépassé — ${description}`);
        }
        await new Promise(resolve => setTimeout(resolve, 5));
    }
}

async function main(): Promise<void> {
    const { service, api, values, inspected, applied, messages, warns, fire, settle } = makeService();
    const internals = service as unknown as {
        flushPendingSync(): Promise<string>;
        pullFromBackend(excludedKeys: Set<string>): Promise<string>;
    };

    // ── 1. Changement ciblé backend, joignable → PUT immédiat ─────────────
    inspected.set(BACKEND_A, 'v1');
    values.set(BACKEND_A, 'v1');
    await fire(BACKEND_A);
    assert.deepEqual(api.calls, [`put:${BACKEND_A}`], 'un PUT est émis pour une clé backend');
    // Le PUT réussi déclenche un rattrapage en arrière-plan (pull initial jamais abouti) :
    // on attend sa fin pour la déterminisme de la suite.
    await settle();

    // ── 2. Backend arrêté → l'écriture part en file, erreur notifiée ──────
    api.unreachable = true;
    inspected.set(BACKEND_A, 'v2');
    values.set(BACKEND_A, 'v2');
    await fire(BACKEND_A);
    assert.equal(pendingSync()[BACKEND_A], 'set', 'la clé est mise en file');
    assert.equal(messages.length, 1, 'un toast d\'erreur est affiché');
    assert.ok(messages[0].includes('reste appliquée localement'), 'le message annonce la reprise');

    // ── 3. Reset (clé absente du scope) backend arrêté → file 'reset' ─────
    inspected.delete(BACKEND_B);
    await fire(BACKEND_B);
    assert.equal(pendingSync()[BACKEND_B], 'reset', 'le reset part en file comme intention reset');

    // ── 4. Backend de retour : un seul PATCH pour les set + DELETE par reset ──
    api.unreachable = false;
    api.calls.length = 0;
    const flush = await internals.flushPendingSync();
    assert.equal(flush, 'ok');
    assert.deepEqual(api.calls, [`patch:${BACKEND_A}`, `delete:${BACKEND_B}`],
        'un seul PATCH pour les sets puis un DELETE par reset');
    assert.deepEqual(api.lastBulk, { [BACKEND_A]: 'v2' }, 'le PATCH repousse la valeur relue au moment de l\'envoi');
    assert.deepEqual(pendingSync(), {}, 'la file est vidée après un flush réussi');

    // ── 5. Reset backend joignable → DELETE immédiat, pas de PUT ──────────
    api.calls.length = 0;
    inspected.delete(BACKEND_B);
    await fire(BACKEND_B);
    assert.deepEqual(api.calls, [`delete:${BACKEND_B}`], 'un reset se traduit en DELETE');

    // ── 6. Clé frontend seule : jamais envoyée, même modifiée ─────────────
    api.calls.length = 0;
    inspected.set(FRONTEND_ONLY, 'x');
    await fire(FRONTEND_ONLY);
    assert.deepEqual(api.calls, [], 'une clé sans cible backend ne part jamais');

    // ── 7. Pull : storedKeys seulement, sensibles et non-backend ignorées ─
    // Les tests 7 à 10 examinent le filtrage du pull en isolation : on repart de
    // l'état qu'aurait laissé un pull complété entre-temps (les modifications des
    // tests 1 à 5 ont marqué A et B dans `userEditedKeys`, ce qui les exclurait
    // légitimement du prochain pull).
    (service as unknown as { userEditedKeys: Set<string> }).userEditedKeys.clear();
    applied.length = 0;
    api.fetchResponse = {
        preferences: {
            [BACKEND_A]: 'depuisBackend',
            [BACKEND_B]: 'b2',
            [SENSITIVE]: null,           // masquée côté backend
            [FRONTEND_ONLY]: 'pirate',   // ne devrait jamais être appliquée
            'autre.clef': 'y'
        },
        storedKeys: [BACKEND_A, BACKEND_B, SENSITIVE, FRONTEND_ONLY]
    };
    const pull = await internals.pullFromBackend(new Set());
    assert.equal(pull, 'ok');
    assert.deepEqual(applied, [[BACKEND_A, 'depuisBackend'], [BACKEND_B, 'b2']],
        'seules les clés backend non sensibles réellement stockées sont appliquées');

    // ── 8. Clé jamais stockée par Flask : le défaut renvoyé n'écrase pas ──
    applied.length = 0;
    values.set(BACKEND_A, 'locale');
    api.fetchResponse = { preferences: { [BACKEND_A]: 'defA' }, storedKeys: [] };
    await internals.pullFromBackend(new Set());
    assert.deepEqual(applied, [], 'une clé absente de storedKeys n\'écrase pas la valeur locale');

    // ── 9. Clé qui vient d'être rejouée : exclue du pull ──────────────────
    applied.length = 0;
    api.fetchResponse = { preferences: { [BACKEND_A]: 'depuisBackend' }, storedKeys: [BACKEND_A] };
    await internals.pullFromBackend(new Set([BACKEND_A]));
    assert.deepEqual(applied, [], 'la clé rejouée vers Flask n\'est pas ré-appliquée');

    // ── 10. Valeur identique : pas de réécriture ──────────────────────────
    applied.length = 0;
    values.set(BACKEND_A, 'identique');
    api.fetchResponse = { preferences: { [BACKEND_A]: 'identique' }, storedKeys: [BACKEND_A] };
    await internals.pullFromBackend(new Set());
    assert.deepEqual(applied, [], 'une valeur déjà identique n\'est pas réécrite');

    // ── 11. Backend injoignable au pull → outcome 'unreachable' ───────────
    api.unreachable = true;
    const outcome = await internals.pullFromBackend(new Set());
    assert.equal(outcome, 'unreachable');

    // ── 12. PATCH groupé refusé 400 → repli unitaire, clé 400 droppée ─────
    api.unreachable = false;
    api.calls.length = 0;
    warns.length = 0;
    values.set(BACKEND_A, 'okA');
    values.set(BACKEND_B, 'mauvaiseValeur');
    setPendingSync({ [BACKEND_A]: 'set', [BACKEND_B]: 'set' });
    api.bulkError = axiosHttpError(400, 'lot invalide');
    api.putErrors.set(BACKEND_B, axiosHttpError(400, 'valeur invalide'));
    const flushRejected = await internals.flushPendingSync();
    assert.equal(flushRejected, 'ok', 'une clé droppée ne fait pas échouer le flush');
    assert.deepEqual(api.calls, [`patch:${BACKEND_A},${BACKEND_B}`, `put:${BACKEND_A}`, `put:${BACKEND_B}`],
        'le PATCH refusé est suivi d\'un PUT unitaire par clé');
    assert.deepEqual(pendingSync(), {}, 'clés acceptées et refusées sortent toutes de la file');
    assert.equal(warns.length, 1, 'un seul warn récapitulatif est affiché');
    assert.ok(warns[0].includes('« B »'), 'le warn cite le libellé de la clé refusée');
    assert.ok(!warns[0].includes('« A »'), 'le warn ne cite pas la clé acceptée');
    api.bulkError = undefined;
    api.putErrors.clear();

    // ── 13. Erreur réseau sur le PATCH groupé → file inchangée ────────────
    api.calls.length = 0;
    setPendingSync({ [BACKEND_A]: 'set', [BACKEND_B]: 'set' });
    api.unreachable = true;
    const flushNetwork = await internals.flushPendingSync();
    assert.equal(flushNetwork, 'unreachable');
    assert.deepEqual(pendingSync(), { [BACKEND_A]: 'set', [BACKEND_B]: 'set' }, 'toute la file est conservée');
    assert.deepEqual(api.calls, [`patch:${BACKEND_A},${BACKEND_B}`], 'aucun envoi unitaire n\'est tenté');
    api.unreachable = false;

    // ── 14. DELETE 404 → la clé reset sort de la file sans warning ────────
    api.calls.length = 0;
    warns.length = 0;
    storage.removeItem(PENDING_KEY);
    setPendingSync({ [BACKEND_B]: 'reset' });
    api.deleteErrors.set(BACKEND_B, axiosHttpError(404));
    const flushDelete404 = await internals.flushPendingSync();
    assert.equal(flushDelete404, 'ok');
    assert.deepEqual(pendingSync(), {}, 'le reset 404 est retiré de la file');
    assert.equal(warns.length, 0, 'un reset 404 n\'est pas signalé comme un rejet');
    api.deleteErrors.clear();

    // ── 15. Cas nominal : PATCH réussi + DELETE réussi → file vide ────────
    api.calls.length = 0;
    warns.length = 0;
    setPendingSync({ [BACKEND_A]: 'set', [BACKEND_B]: 'reset' });
    const flushNominal = await internals.flushPendingSync();
    assert.equal(flushNominal, 'ok');
    assert.deepEqual(api.calls, [`patch:${BACKEND_A}`, `delete:${BACKEND_B}`]);
    assert.deepEqual(pendingSync(), {}, 'la file est vidée');
    assert.equal(warns.length, 0, 'aucun warning au nominal');

    // ── 16. PUT unitaire en 5xx → la clé reste en file, retour 'error' ────
    api.calls.length = 0;
    warns.length = 0;
    setPendingSync({ [BACKEND_A]: 'set', [BACKEND_B]: 'set' });
    api.bulkError = axiosHttpError(400, 'lot invalide');
    api.putErrors.set(BACKEND_B, axiosHttpError(500));
    const flush5xx = await internals.flushPendingSync();
    assert.equal(flush5xx, 'error', 'un reste 5xx donne un outcome error');
    assert.deepEqual(pendingSync(), { [BACKEND_B]: 'set' }, 'seule la clé en 5xx reste en file');
    assert.equal(warns.length, 0, 'un 5xx n\'est pas un rejet définitif');
    api.bulkError = undefined;
    api.putErrors.clear();
    storage.removeItem(PENDING_KEY);

    // ── 17. Écho du pull ignoré : aucun PUT pour la valeur appliquée ─────
    // Le mock `set` rediffuse l'événement de changement comme le vrai PreferenceService :
    // si l'écho n'était pas reconnu, chaque pull repousserait les valeurs vers Flask.
    const echoT = makeService();
    const echoInternals = echoT.service as unknown as {
        pullFromBackend(excludedKeys: Set<string>): Promise<string>;
    };
    echoT.api.fetchResponse = { preferences: { [BACKEND_A]: 'X' }, storedKeys: [BACKEND_A] };
    const echoPull = await echoInternals.pullFromBackend(new Set());
    assert.equal(echoPull, 'ok');
    await echoT.settle();
    assert.deepEqual(echoT.api.calls, [], 'l\'écho du pull ne déclenche aucun PUT');
    await echoT.fire(BACKEND_A);
    assert.deepEqual(echoT.api.calls, [], 'un événement redélivré avec la même valeur reste ignoré');

    // ── 18. Modification utilisateur après le pull propagée (PUT Y) ──────
    echoT.api.calls.length = 0;
    await echoT.userSet(BACKEND_A, 'Y');
    assert.deepEqual(echoT.api.calls, [`put:${BACKEND_A}`], 'la modification utilisateur après le pull est poussée');
    assert.equal(echoT.api.putValues.get(BACKEND_A), 'Y', 'le PUT porte la nouvelle valeur utilisateur');

    // ── 19. Réécriture de la valeur du pull après divergence → PUT ───────
    // L'entrée d'écho a été consommée par le PUT Y : sans cette consommation, le retour
    // à X serait masqué et le backend resterait à Y.
    await echoT.userSet(BACKEND_A, 'X');
    assert.deepEqual(echoT.api.calls, [`put:${BACKEND_A}`, `put:${BACKEND_A}`],
        'le retour à la valeur appliquée par le pull est poussé malgré l\'écho initial');
    assert.equal(echoT.api.putValues.get(BACKEND_A), 'X');

    // ── 20. Reset après pull propagé en DELETE ───────────────────────────
    const rst = makeService();
    const rstInternals = rst.service as unknown as {
        pullFromBackend(excludedKeys: Set<string>): Promise<string>;
    };
    rst.api.fetchResponse = { preferences: { [BACKEND_A]: 'X' }, storedKeys: [BACKEND_A] };
    await rstInternals.pullFromBackend(new Set());
    await rst.settle();
    rst.api.calls.length = 0;
    // La réinitialisation fait revenir la valeur au défaut du schéma ('defA' ≠ X).
    rst.values.delete(BACKEND_A);
    rst.inspected.delete(BACKEND_A);
    await rst.fire(BACKEND_A);
    assert.deepEqual(rst.api.calls, [`delete:${BACKEND_A}`], 'le reset après pull est propagé en DELETE');

    // ── 21. Rattrapage événementiel : écriture directe réussie + file non vide ──
    const ev = makeService();
    storage.removeItem(PENDING_KEY);
    setPendingSync({ [BACKEND_B]: 'set' });
    ev.values.set(BACKEND_B, 'enAttente');
    await ev.userSet(BACKEND_A, 'direct');
    await ev.settle();
    assert.deepEqual(ev.api.calls, [`put:${BACKEND_A}`, `patch:${BACKEND_B}`],
        'l\'écriture directe réussie déclenche le flush des autres clés en attente');
    assert.deepEqual(pendingSync(), {}, 'la file est vidée par le rattrapage événementiel');

    // ── 22. Exclusion mutuelle : deux déclenchements rapprochés = une passe ──
    const mx = makeService();
    storage.removeItem(PENDING_KEY);
    setPendingSync({ [BACKEND_B]: 'set' });
    mx.values.set(BACKEND_B, 'x');
    const mxInternals = mx.service as unknown as { triggerCatchUpPass(): void };
    mxInternals.triggerCatchUpPass();
    mxInternals.triggerCatchUpPass();
    await mx.settle();
    assert.equal(mx.api.fetchCount, 1, 'deux déclenchements rapprochés ne produisent qu\'une seule passe');
    storage.removeItem(PENDING_KEY);

    // ── 23. Retry post-abandon : le minuteur de rattrapage complète l'initialisation ──
    const tm = makeService();
    storage.removeItem(PENDING_KEY);
    const tmInternals = tm.service as unknown as {
        backendRetryDelaysMs: number[];
        catchUpRetryDelayMs: number;
        initializationTask?: Promise<void>;
        initialPullCompleted: boolean;
        catchUpTimer: unknown;
    };
    // Délais réduits grâce aux propriétés d'instance prévues pour les tests.
    tmInternals.backendRetryDelaysMs = [1, 1];
    tmInternals.catchUpRetryDelayMs = 20;
    tm.api.unreachable = true;
    await tm.service.initialize();
    await waitUntil(() => tmInternals.initializationTask !== undefined, 500, 'démarrage de l\'initialisation');
    await tmInternals.initializationTask;
    assert.equal(tmInternals.initialPullCompleted, false, 'le pull initial n\'a pas abouti (backend injoignable)');
    assert.notEqual(tmInternals.catchUpTimer, undefined, 'le rattrapage périodique est activé après épuisement de la boucle');
    // Le backend devient joignable APRÈS la fenêtre de démarrage.
    tm.api.unreachable = false;
    tm.api.fetchResponse = { preferences: { [BACKEND_A]: 'retourBackend' }, storedKeys: [BACKEND_A] };
    await waitUntil(() => tmInternals.initialPullCompleted, 2000, 'pull de rattrapage abouti');
    assert.equal(tm.values.get(BACKEND_A), 'retourBackend', 'le rattrapage périodique a fini par appliquer les valeurs du backend');
    assert.equal(tmInternals.catchUpTimer, undefined, 'le minuteur de rattrapage est arrêté après le premier pull abouti');
    await tm.settle();

    // ── 24. Édition utilisateur avant application dans le pull : le snapshot perd ──
    // Scénario : le snapshot backend (X) est périmé parce que l'utilisateur a passé la
    // clé à Y après sa capture — le pull ne doit pas écraser la modification.
    const sk = makeService();
    storage.removeItem(PENDING_KEY);
    const skInternals = sk.service as unknown as {
        pullFromBackend(excludedKeys: Set<string>): Promise<string>;
        remoteAppliedValues: Map<string, unknown>;
    };
    // Un premier pull à vide complète l'initialisation : l'écriture suivante ne déclenche
    // pas de rattrapage en arrière-plan (qui viderait `userEditedKeys` avant le pull testé).
    sk.api.fetchResponse = { preferences: {}, storedKeys: [] };
    await skInternals.pullFromBackend(new Set());
    await sk.settle();
    await sk.userSet(BACKEND_A, 'Y');
    assert.deepEqual(sk.api.calls, [`put:${BACKEND_A}`], 'l\'édition utilisateur est poussée vers le backend');
    // Le snapshot du pull contient encore X (périmé) pour la même clé.
    sk.api.fetchResponse = { preferences: { [BACKEND_A]: 'X' }, storedKeys: [BACKEND_A] };
    sk.applied.length = 0;
    const skipPull = await skInternals.pullFromBackend(new Set());
    assert.equal(skipPull, 'ok');
    assert.ok(!sk.applied.some(([key, value]) => key === BACKEND_A && value === 'X'),
        'la valeur périmée du snapshot n\'est pas appliquée');
    assert.equal(sk.values.get(BACKEND_A), 'Y', 'la modification utilisateur prime sur le snapshot du pull');
    assert.ok(!skInternals.remoteAppliedValues.has(BACKEND_A),
        'aucune entrée d\'écho n\'est créée pour la clé sautée (rien ne masque ses événements ultérieurs)');

    // ── 25. Pull suivant non affecté : l'ensemble est vidé en fin de pull ──
    sk.api.fetchResponse = { preferences: { [BACKEND_A]: 'Z' }, storedKeys: [BACKEND_A] };
    sk.applied.length = 0;
    const nextPull = await skInternals.pullFromBackend(new Set());
    assert.equal(nextPull, 'ok');
    assert.deepEqual(sk.applied, [[BACKEND_A, 'Z']], 'le pull suivant applique de nouveau la clé');
    assert.equal(sk.values.get(BACKEND_A), 'Z');

    console.log('preference-sync-service: OK');
}

main().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
