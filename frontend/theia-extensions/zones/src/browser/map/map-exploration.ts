import type { MapGeocache } from './map-layer-manager';

/**
 * Filtre d'exploration de la carte : recherche textuelle, type de cache et
 * état (trouvée, corrigée, résolution, statut archivé/désactivé).
 */
export interface MapFilter {
    /** Sous-chaîne recherchée dans le code GC ou le nom (casse et accents ignorés). */
    query: string;
    /** Type de cache exact (`cache_type`), vide = tous. */
    type: string;
    state: 'all' | 'unfound' | 'found' | 'solved' | 'progress' | 'corrected' | 'disabled' | 'archived';
}

export const EMPTY_MAP_FILTER: MapFilter = { query: '', type: '', state: 'all' };

/** Filtre vide = aucune contrainte (chemin rapide, liste inchangée). */
export function isEmptyMapFilter(filter: MapFilter): boolean {
    return filter.query.trim() === '' && filter.type === '' && filter.state === 'all';
}

const fold = (value: string): string =>
    value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();


export function matchesMapFilter(gc: MapGeocache, filter: MapFilter): boolean {
    const query = fold(filter.query.trim());
    if (query) {
        const haystack = `${gc.gc_code ?? ''} ${gc.name ?? ''}`;
        if (!fold(haystack).includes(query)) {
            return false;
        }
    }

    if (filter.type && gc.cache_type !== filter.type) {
        return false;
    }

    const status = (gc.status ?? '').trim().toLowerCase();
    switch (filter.state) {
        case 'all':
            return true;
        case 'unfound':
            // `found` inconnu (undefined) n'est jamais assimilé à « non trouvée ».
            return gc.found === false;
        case 'found':
            return gc.found === true;
        case 'solved':
            return gc.solved === 'solved';
        case 'progress':
            return gc.solved === 'in_progress';
        case 'corrected':
            return gc.is_corrected === true;
        case 'disabled':
            return status === 'disabled' || status === 'temporarily_disabled';
        case 'archived':
            return status === 'archived';
        default:
            return true;
    }
}

export interface MapBadge {
    label: string;
    symbol: string;
    color: string;
}

/**
 * Couleurs des pastilles d'état, suffisamment foncées pour rester lisibles en
 * contour sur carte claire et en texte sur thème sombre. Partagées entre les
 * pastilles de la carte, la légende du panneau « Filtrer » et les chips du popup.
 */
export const MAP_BADGE_COLORS = {
    archived: '#64748b',
    disabled: '#c92a2a',
    found: '#167144',
    corrected: '#1971c2',
    solved: '#066971',
    progress: '#835c00'
} as const;

/** Légende des pastilles (panneau « Filtrer », cohérente avec la carte). */
export const MAP_BADGE_LEGEND: MapBadge[] = [
    { label: 'Archivée', symbol: '×', color: MAP_BADGE_COLORS.archived },
    { label: 'Désactivée', symbol: '!', color: MAP_BADGE_COLORS.disabled },
    { label: 'Trouvée', symbol: '✓', color: MAP_BADGE_COLORS.found },
    { label: 'Corrigée', symbol: '◎', color: MAP_BADGE_COLORS.corrected },
    { label: 'Résolue', symbol: 'S', color: MAP_BADGE_COLORS.solved },
    { label: 'En cours', symbol: '…', color: MAP_BADGE_COLORS.progress }
];

/**
 * Pastilles d'état ordonnées (la première dispo est affichée sur l'icône).
 * Ne confond jamais « résolu » (formule trouvée) et « corrigé » (coordonnées
 * remplacées) : ce sont deux faits indépendants.
 */
export function mapBadges(gc: {
    found?: boolean;
    solved?: string;
    is_corrected?: boolean;
    status?: string;
}): MapBadge[] {
    const badges: MapBadge[] = [];
    const status = (gc.status ?? '').trim().toLowerCase();
    if (status === 'archived') {
        badges.push({ label: 'Archivée', symbol: '×', color: MAP_BADGE_COLORS.archived });
    } else if (status === 'disabled' || status === 'temporarily_disabled') {
        badges.push({ label: 'Désactivée', symbol: '!', color: MAP_BADGE_COLORS.disabled });
    }
    if (gc.found === true) {
        badges.push({ label: 'Trouvée', symbol: '✓', color: MAP_BADGE_COLORS.found });
    }
    if (gc.is_corrected === true) {
        badges.push({ label: 'Corrigée', symbol: '◎', color: MAP_BADGE_COLORS.corrected });
    }
    if (gc.solved === 'solved') {
        badges.push({ label: 'Résolue', symbol: 'S', color: MAP_BADGE_COLORS.solved });
    } else if (gc.solved === 'in_progress') {
        badges.push({ label: 'Résolution en cours', symbol: '…', color: MAP_BADGE_COLORS.progress });
    }
    return badges;
}

/**
 * Distance de regroupement (px) adaptée au zoom : large quand on voit une
 * région entière, resserrée quand on descend dans le détail.
 */
export function clusterDistanceForZoom(zoom: number): number {
    if (zoom < 10) {
        return 52;
    }
    if (zoom < 14) {
        return 40;
    }
    if (zoom < 17) {
        return 28;
    }
    return 20;
}
