/**
 * Types partagés de l'exécution groupée de plugins.
 *
 * Extraits du widget batch pour être réutilisés sans dépendance circulaire
 * par le composant de ligne de résultat (batch-result-row) et les helpers
 * purs (batch-utils).
 */

import { PluginResult } from '../common/plugin-protocol';

/**
 * Contexte de géocache pour l'exécution groupée
 */
export interface BatchGeocacheContext {
    id: number;
    gc_code: string;
    name: string;
    original_latitude?: number;
    original_longitude?: number;
    original_coordinates_raw?: string;
    coordinates?: {
        latitude: number;
        longitude: number;
        coordinates_raw?: string;
    };
    description?: string;
    hint?: string;
    difficulty?: number;
    terrain?: number;
    waypoints?: any[];
}

/**
 * Statut d'exécution individuel
 */
export type GeocacheExecutionStatus = 'pending' | 'executing' | 'completed' | 'error';

/**
 * Résultat d'exécution pour une géocache
 */
export interface BatchGeocacheResult {
    geocacheId: number;
    gcCode: string;
    name: string;
    status: GeocacheExecutionStatus;
    result?: PluginResult;
    error?: string;
    coordinates?: {
        latitude: number;
        longitude: number;
        formatted: string;
    };
    executionTime?: number;
    startedAt?: Date;
    completedAt?: Date;
}
