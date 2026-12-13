/**
 * Ouverture des cartes : combinaisons mode × contexte, persistance
 * localStorage entre « rechargements », repli mémoire quand le stockage est
 * bloqué et événement fenêtre émis au changement.
 */
import * as assert from 'assert/strict';
import {
    MAP_OPENING_CHANGED_EVENT,
    readMapOpening,
    setMapOpening,
    shouldOpenContextMap
} from '../map/map-auto-open';

function fakeStorage(): Storage {
    const map = new Map<string, string>();
    return {
        getItem: (k: string) => map.get(k) ?? null,
        setItem: (k: string, v: string) => { map.set(k, String(v)); },
        removeItem: (k: string) => { map.delete(k); },
        clear: () => map.clear(),
        key: (i: number) => [...map.keys()][i] ?? null,
        get length() { return map.size; }
    } as Storage;
}

function withWindow(storage: Storage | 'blocked' | undefined, fn: () => void): void {
    const g = globalThis as any;
    const previous = g.window;
    if (storage === undefined) {
        delete g.window;
    } else if (storage === 'blocked') {
        g.window = {
            get localStorage(): Storage {
                throw new Error('denied');
            },
            dispatchEvent: () => true
        };
    } else {
        g.window = { localStorage: storage, dispatchEvent: () => true };
    }
    try {
        fn();
    } finally {
        if (previous === undefined) {
            delete g.window;
        } else {
            g.window = previous;
        }
    }
}

function testShouldOpenContextMap(): void {
    // automatic : zone + fiche
    assert.equal(shouldOpenContextMap('automatic', 'zone'), true);
    assert.equal(shouldOpenContextMap('automatic', 'geocache'), true);
    // zone : carte de zone seulement, les fiches n'ouvrent plus de carte
    assert.equal(shouldOpenContextMap('zone', 'zone'), true);
    assert.equal(shouldOpenContextMap('zone', 'geocache'), false);
    // manual : jamais automatique
    assert.equal(shouldOpenContextMap('manual', 'zone'), false);
    assert.equal(shouldOpenContextMap('manual', 'geocache'), false);
}

function testPersistenceAndDefaults(): void {
    const store = fakeStorage();
    withWindow(store, () => {
        assert.equal(readMapOpening(), 'automatic', 'défaut = comportement existant');
        setMapOpening('manual');
        assert.equal(readMapOpening(), 'manual');
        setMapOpening('zone');
        assert.equal(readMapOpening(), 'zone');
    });
    // Nouveau « chargement » : autre objet window, même stockage → valeur relue.
    const store2 = fakeStorage();
    store2.setItem('geoapp.map.contextOpening', 'manual');
    withWindow(store2, () => {
        assert.equal(readMapOpening(), 'manual', 'manual persiste entre rechargements');
    });
    // Valeur invalide → retombe sur la mémoire/défaut sans planter.
    const store3 = fakeStorage();
    store3.setItem('geoapp.map.contextOpening', 'nonsense');
    withWindow(store3, () => {
        const v = readMapOpening();
        assert.ok(v === 'manual' || v === 'automatic', `repli mémoire/défaut, got ${v}`);
    });
}

function testBlockedStorageFallback(): void {
    withWindow('blocked', () => {
        setMapOpening('manual');
        assert.equal(readMapOpening(), 'manual', 'mémoire couvre la session');
        setMapOpening('automatic');
        assert.equal(readMapOpening(), 'automatic');
    });
    withWindow(undefined, () => {
        // Sans window du tout (tests, SSR) : pas d'exception.
        setMapOpening('zone');
        assert.equal(readMapOpening(), 'zone');
        setMapOpening('automatic');
    });
}

function testChangeEvent(): void {
    let fired = 0;
    const g = globalThis as any;
    const previous = g.window;
    g.window = {
        localStorage: fakeStorage(),
        dispatchEvent: (event: Event) => {
            if (event.type === MAP_OPENING_CHANGED_EVENT) {
                fired++;
            }
            return true;
        }
    };
    try {
        setMapOpening('zone');
        assert.equal(fired, 1, 'l\u2019onglet courant est notifié');
    } finally {
        g.window = previous;
    }
}

function testPendingChoiceSurvivesReadableStorage(): void {
    // Régression : stockage lisible ('automatic' stocké) mais écriture bloquée
    // — un choix « manual » ne doit pas être écrasé par la valeur stockée.
    const store = fakeStorage();
    store.setItem('geoapp.map.contextOpening', 'automatic');
    store.setItem = () => { throw new Error('quota'); };
    withWindow(store, () => {
        setMapOpening('manual');
        assert.equal(readMapOpening(), 'manual', 'choix en attente prioritaire sur la valeur stockée');
    });
    // Réarme l'état module pour ne pas polluer d'autres imports.
    withWindow('blocked', () => setMapOpening('automatic'));
}

testShouldOpenContextMap();
testPersistenceAndDefaults();
testBlockedStorageFallback();
testChangeEvent();
testPendingChoiceSurvivesReadableStorage();

console.log('map-auto-open tests: all passed');
