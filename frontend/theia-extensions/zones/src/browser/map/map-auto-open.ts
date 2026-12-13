/**
 * Ouverture automatique des cartes contextuelles (carte de zone au chargement,
 * carte dédiée à l'ouverture d'une fiche). Réglage local à l'appareil, sans
 * écriture dans les préférences : `localStorage` quand il est accessible,
 * repli en mémoire sinon (navigation privée / stockage bloqué).
 */

export type MapOpening = 'automatic' | 'zone' | 'manual';

const STORAGE_KEY = 'geoapp.map.contextOpening';
const CHANGE_EVENT = 'geoapp-map-opening-changed';

let memoryValue: MapOpening = 'automatic';
// Dernier choix non persisté : une lecture du stockage qui réussirait encore
// (ex. 'automatic' stocké) ne doit pas écraser un set bloqué en écriture.
let pending: MapOpening | undefined;

function normalize(value: unknown): MapOpening | undefined {
    return value === 'automatic' || value === 'zone' || value === 'manual' ? value : undefined;
}

export function readMapOpening(): MapOpening {
    if (pending) {
        return pending;
    }
    try {
        const stored = normalize(window.localStorage.getItem(STORAGE_KEY));
        if (stored) {
            memoryValue = stored;
            return stored;
        }
    } catch {
        // Stockage inaccessible : repli mémoire.
    }
    return memoryValue;
}

export function setMapOpening(value: MapOpening): void {
    memoryValue = value;
    try {
        window.localStorage.setItem(STORAGE_KEY, value);
        pending = undefined;
    } catch {
        // Écriture bloquée : ce choix prime jusqu'à une écriture réussie.
        pending = value;
    }
    try {
        window.dispatchEvent(new Event(CHANGE_EVENT));
    } catch {
        // Sans fenêtre (tests) : l'événement est facultatif.
    }
}

export const MAP_OPENING_CHANGED_EVENT = CHANGE_EVENT;

/**
 * Une carte contextuelle s'ouvre-t-elle d'elle-même pour ce contexte ?
 * 'automatic' : zone et fiche ; 'zone' : la carte de zone seulement (les fiches
 * n'ouvrent plus leur carte) ; 'manual' : jamais — bouton « Carte » explicite.
 */
export function shouldOpenContextMap(mode: MapOpening, context: 'zone' | 'geocache'): boolean {
    switch (mode) {
        case 'automatic':
            return true;
        case 'zone':
            return context === 'zone';
        default:
            return false;
    }
}
