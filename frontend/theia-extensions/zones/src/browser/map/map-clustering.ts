import Cluster from 'ol/source/Cluster';
import VectorSource from 'ol/source/Vector';
import { Feature } from 'ol';
import { Point } from 'ol/geom';

/**
 * Configuration du clustering pour les géocaches
 */
export interface ClusterConfig {
    /** Distance en pixels pour grouper les features */
    distance: number;
    /** Nombre minimum de features pour former un cluster */
    minDistance: number;
}

/**
 * Configuration par défaut du clustering
 */
export const DEFAULT_CLUSTER_CONFIG: ClusterConfig = {
    distance: 50,
    minDistance: 20
};

/**
 * Crée une source de clustering à partir d'une source vectorielle
 */
export function createClusterSource(
    vectorSource: VectorSource<Feature<Point>>,
    config: Partial<ClusterConfig> = {}
): any {
    const finalConfig = { ...DEFAULT_CLUSTER_CONFIG, ...config };

    const clusterSource = new Cluster({
        distance: finalConfig.distance,
        minDistance: finalConfig.minDistance,
        source: vectorSource,
        // Fonction pour déterminer si on doit créer un cluster en fonction du zoom
        geometryFunction: (feature) => {
            return feature.getGeometry() as Point;
        }
    });

    return clusterSource;
}


