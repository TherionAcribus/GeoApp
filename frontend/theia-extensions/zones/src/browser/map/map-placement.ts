import type { MapContext } from './map-widget';

export type MapArea = 'main' | 'bottom';

/**
 * Présentation d'une carte transmise du widget à la barre d'outils : zone
 * d'affichage courante, état d'agrandissement et actions de déplacement.
 */
export interface MapPresentation {
    area: MapArea;
    maximized: boolean;
    onMove: () => void;
    onMaximize: () => void;
}

/**
 * Zone préférée pour un type de carte : les cartes contextuelles restent dans
 * le panneau inférieur ; les cartes libres (`general`, `custom`) vont dans la
 * zone principale sauf choix contraire mémorisé de l'utilisateur.
 */
export function mapArea(type: MapContext['type'], saved?: string | null): MapArea {
    return type === 'general' || type === 'custom' ? (saved === 'bottom' ? 'bottom' : 'main') : 'bottom';
}

export function preferredMapArea(type: MapContext['type']): MapArea {
    try {
        return mapArea(type, localStorage.getItem(`geoapp.map.area.${type}`));
    } catch {
        return mapArea(type);
    }
}

export function rememberMapArea(type: MapContext['type'], area: MapArea): void {
    if (type === 'general' || type === 'custom') {
        try {
            localStorage.setItem(`geoapp.map.area.${type}`, area);
        } catch {
            // Stockage indisponible : le déplacement reste possible.
        }
    }
}
