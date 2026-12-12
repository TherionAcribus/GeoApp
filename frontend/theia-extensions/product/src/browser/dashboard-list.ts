import * as React from 'react';

export interface SectionState<T> {
    status: 'loading' | 'ready' | 'error';
    items: T[];
    error?: string;
}

function initial<T>(): SectionState<T> {
    return { status: 'loading', items: [] };
}

/**
 * Chargement asynchrone d'une liste du tableau de bord : état loading/ready/error
 * isolé par section, résultats périmés ignorés (flag `stale`), `retry` pour
 * relancer, `revision` pour recharger au retour sur la page, `enabled` pour ne
 * charger qu'à la demande (sélecteurs ouverts, panneaux repliés).
 */
export function useDashboardList<T>(
    fetchItems: () => Promise<T[]>,
    revision: number,
    enabled: boolean = true
): readonly [SectionState<T>, () => void] {
    const [state, setState] = React.useState<SectionState<T>>(initial);
    const [attempt, retry] = React.useReducer((v: number) => v + 1, 0);
    React.useEffect(() => {
        if (!enabled) {
            return;
        }
        let stale = false;
        setState(initial<T>());
        fetchItems().then(
            items => { if (!stale) { setState({ status: 'ready', items }); } },
            () => { if (!stale) { setState({ status: 'error', items: [] }); } }
        );
        return () => { stale = true; };
    }, [fetchItems, revision, attempt, enabled]);
    return [state, retry] as const;
}
