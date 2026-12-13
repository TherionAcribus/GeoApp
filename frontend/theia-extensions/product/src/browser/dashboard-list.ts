import * as React from 'react';

export interface SectionState<T> {
    status: 'loading' | 'ready' | 'error';
    items: T[];
    error?: string;
    /** Rechargement en cours avec des items déjà affichés. */
    refreshing?: boolean;
    /** Dernier rechargement en échec ; les items affichés sont conservés. */
    refreshError?: boolean;
}

function initial<T>(): SectionState<T> {
    return { status: 'loading', items: [] };
}

/**
 * Chargement asynchrone d'une liste du tableau de bord : état loading/ready/error
 * isolé par section, résultats périmés ignorés (flag `stale`), `retry` pour
 * relancer, `revision` pour recharger au retour sur la page, `enabled` pour ne
 * charger qu'à la demande (sélecteurs ouverts, panneaux repliés).
 * Un rechargement de la même source conserve les items affichés (refreshing) ;
 * seuls un changement de source (autre scope) ou une réactivation repartent à zéro.
 */
export function useDashboardList<T>(
    fetchItems: () => Promise<T[]>,
    revision: number,
    enabled: boolean = true
): readonly [SectionState<T>, () => void] {
    const [state, setState] = React.useState<SectionState<T>>(initial);
    const [attempt, retry] = React.useReducer((v: number) => v + 1, 0);
    const lastFetch = React.useRef(fetchItems);
    const wasEnabled = React.useRef(enabled);
    React.useEffect(() => {
        const newSource = lastFetch.current !== fetchItems || !wasEnabled.current;
        lastFetch.current = fetchItems;
        wasEnabled.current = enabled;
        if (!enabled) {
            return;
        }
        let stale = false;
        setState(prev =>
            newSource || prev.status === 'loading' || prev.items.length === 0
                ? initial<T>()
                : { status: 'ready', items: prev.items, refreshing: true }
        );
        fetchItems().then(
            items => { if (!stale) { setState({ status: 'ready', items }); } },
            () => {
                if (stale) {
                    return;
                }
                setState(prev => prev.items.length
                    ? { status: 'ready', items: prev.items, refreshError: true }
                    : { status: 'error', items: [] });
            }
        );
        return () => { stale = true; };
    }, [fetchItems, revision, attempt, enabled]);
    return [state, retry] as const;
}
