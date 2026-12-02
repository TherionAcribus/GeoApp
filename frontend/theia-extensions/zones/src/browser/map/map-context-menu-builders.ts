/**
 * Construction des entrées du menu contextuel de la carte.
 *
 * Ces fonctions sont pures vis-à-vis d'OpenLayers : elles reçoivent les
 * propriétés de la feature cliquée et un objet de dépendances lu au moment du
 * clic (callbacks, sélection, géocaches affichées), et renvoient les entrées
 * du menu. Le branchement — quel builder pour quelle feature — reste dans
 * `map-view.tsx`.
 */
import { ContextMenuItem } from '../context-menu';
import type { ImportAroundCenter } from '../import-around-dialog';
import { MapGeocache } from './map-layer-manager';
import { GeocacheFeatureProperties, GROUP_HIGHLIGHT_COLORS } from './map-geocache-style-sprite';
import { formatGeocachingCoordinates } from './map-utils';

/** Propriétés des features sur lesquelles un menu peut s'ouvrir. */
export type MenuFeatureProperties = GeocacheFeatureProperties & {
    isDetectedCoordinate?: boolean;
    formatted?: string;
    pluginName?: string;
    gcCode?: string;
    geocacheId?: number;
    latDecimal?: number;
    lonDecimal?: number;
    waypointTitle?: string;
    waypointNote?: string;
    sourceResultText?: string;
    bruteForceId?: string;
};

/** Dépendances lues au moment du clic droit (jamais capturées à l'avance). */
export interface MapMenuDeps {
    callbacks: {
        onAddWaypoint?: (options: { gcCoords: string; title?: string; note?: string; autoSave?: boolean }) => void;
        onAddWaypointFromDetected?: (geocacheId: number, options: { gcCoords: string; title?: string; note?: string; autoSave?: boolean }) => void;
        onDeleteWaypoint?: (waypointId: number) => void;
        onSetWaypointAsCorrectedCoords?: (waypointId: number) => void;
        onSetDetectedAsCorrectedCoords?: (geocacheId: number, gcCoords: string) => void;
        openGeocacheDetails: (geocacheId: number, geocacheName?: string, gcCode?: string) => void;
    };
    onImportAround?: (center: ImportAroundCenter) => void;
    /** Retour visuel des copies dans le presse-papiers. */
    onNotify?: (kind: 'info' | 'warn' | 'error', message: string) => void;
    onChangeListSelection?: (geocacheIds: number[], mode: 'toggle' | 'add' | 'remove' | 'clear') => void;
    selectedGeocacheIds: ReadonlySet<number>;
    geocaches: MapGeocache[];
    groupHighlights: ReadonlyMap<number, string>;
    setGroupHighlights: (next: ReadonlyMap<number, string>) => void;
}

/**
 * Bascule la sélection du tableau pour les caches données. Sur un groupe, on
 * choisit une action unique (tout ajouter, ou tout retirer si tout est déjà
 * coché) plutôt que d'inverser cache par cache, ce qui serait imprévisible.
 */
export function requestListSelection(
    ids: number[],
    selectedGeocacheIds: ReadonlySet<number>,
    onChangeListSelection: MapMenuDeps['onChangeListSelection']
): void {
    if (ids.length === 0 || !onChangeListSelection) {
        return;
    }
    if (ids.length === 1) {
        onChangeListSelection(ids, 'toggle');
        return;
    }
    const allSelected = ids.every(id => selectedGeocacheIds.has(id));
    onChangeListSelection(ids, allSelected ? 'remove' : 'add');
}

/**
 * Points rattachés à une géocache : ses waypoints géolocalisés, plus ses
 * coordonnées d'origine lorsqu'elle est corrigée (elles apparaissent sur la carte
 * comme un point supplémentaire). Sans aucun point lié, entourer la cache n'aurait
 * rien à unifier : l'option n'est alors pas proposée.
 */
export function countLinkedPoints(geocache: MapGeocache | undefined): number {
    if (!geocache) {
        return 0;
    }
    let count = (geocache.waypoints || []).filter(wp => wp.latitude != null && wp.longitude != null).length;
    if (geocache.is_corrected && geocache.original_latitude != null && geocache.original_longitude != null) {
        count++;
    }
    return count;
}

/**
 * Choisit la prochaine couleur de regroupement : la première de la palette qui
 * n'est pas déjà utilisée, sinon on repart au début (au-delà de 8 groupes,
 * distinguer les teintes n'a de toute façon plus de sens).
 */
function pickNextGroupColor(used: ReadonlyMap<number, string>): string {
    const taken = new globalThis.Set(used.values());
    const free = GROUP_HIGHLIGHT_COLORS.find(entry => !taken.has(entry.color));
    return (free ?? GROUP_HIGHLIGHT_COLORS[used.size % GROUP_HIGHLIGHT_COLORS.length]).color;
}

/**
 * Entrées de menu contextuel pour entourer une géocache et ses waypoints d'un
 * cercle de couleur. Utilisées aussi bien depuis le point de la cache que depuis
 * l'un de ses waypoints : dans les deux cas, c'est le groupe entier qui est visé.
 */
export function buildGroupHighlightMenuItems(
    geocacheId: number,
    current: ReadonlyMap<number, string>,
    apply: (next: ReadonlyMap<number, string>) => void
): ContextMenuItem[] {
    const activeColor = current.get(geocacheId);

    const setColor = (color: string | undefined): void => {
        const next = new globalThis.Map(current);
        if (color) {
            next.set(geocacheId, color);
        } else {
            next.delete(geocacheId);
        }
        apply(next);
    };

    const colorSubmenu: ContextMenuItem[] = GROUP_HIGHLIGHT_COLORS.map(entry => ({
        label: entry.label,
        icon: '⬤',
        checked: activeColor === entry.color,
        action: () => setColor(entry.color)
    }));

    const items: ContextMenuItem[] = [{ separator: true }];

    if (activeColor) {
        items.push({
            label: 'Changer la couleur du cercle',
            icon: '🎨',
            submenu: colorSubmenu
        });
        items.push({
            label: 'Retirer le cercle',
            icon: '⭕',
            danger: true,
            action: () => setColor(undefined)
        });
    } else {
        items.push({
            label: 'Entourer la cache et ses waypoints',
            icon: '⭕',
            action: () => setColor(pickNextGroupColor(current))
        });
        items.push({
            label: 'Entourer avec la couleur…',
            icon: '🎨',
            submenu: colorSubmenu
        });
    }

    if (current.size > 0) {
        items.push({
            label: `Retirer tous les cercles (${current.size})`,
            icon: '🧹',
            action: () => apply(new globalThis.Map())
        });
    }

    return items;
}


/** Copie dans le presse-papiers avec retour visuel si le canal est fourni. */
function copyToClipboard(text: string, deps: MapMenuDeps, whatCopied: string): void {
    navigator.clipboard.writeText(text);
    deps.onNotify?.('info', `${whatCopied} copié dans le presse-papiers.`);
}

/** Menu pour waypoint existant. */
export function buildWaypointMenuItems(props: MenuFeatureProperties, deps: MapMenuDeps): ContextMenuItem[] {
    const waypointDisplayName = props.waypointLabel || props.name || 'Sans nom';
    const items: ContextMenuItem[] = [
        {
            label: `📌 Waypoint: ${waypointDisplayName}`,
            disabled: true
        },
        { separator: true }
    ];

    // Option pour définir comme coordonnées corrigées
    if (deps.callbacks.onSetWaypointAsCorrectedCoords && props.waypointId !== undefined) {
        items.push({
            label: 'Définir comme coordonnées corrigées',
            icon: '📍',
            action: () => {
                deps.callbacks.onSetWaypointAsCorrectedCoords!(props.waypointId!);
            }
        });
    }

    // Option pour supprimer le waypoint
    if (deps.callbacks.onDeleteWaypoint && props.waypointId !== undefined) {
        items.push({
            label: 'Supprimer le waypoint',
            icon: '🗑️',
            action: () => {
                deps.callbacks.onDeleteWaypoint!(props.waypointId!);
            }
        });
    }

    // Regroupement : depuis un waypoint, c'est la cache parente et
    // tous ses points frères que l'on entoure.
    if (props.parentGeocacheId !== undefined) {
        items.push(...buildGroupHighlightMenuItems(
            props.parentGeocacheId,
            deps.groupHighlights,
            deps.setGroupHighlights
        ));
    }

    return items;
}

/** Menu pour coordonnée détectée (plugin, brute force). */
export function buildDetectedCoordinateMenuItems(props: MenuFeatureProperties, deps: MapMenuDeps): ContextMenuItem[] {
    const lat = props.latDecimal;
    const lon = props.lonDecimal;
    const gcCoords = lat !== undefined && lon !== undefined
        ? formatGeocachingCoordinates(lon, lat)
        : props.formatted || 'Coordonnées inconnues';

    const waypointTitle = props.waypointTitle || props.pluginName || 'Coordonnée détectée';
    const waypointNote = props.waypointNote || props.sourceResultText || props.formatted || '';

    const items: ContextMenuItem[] = [
        {
            label: waypointTitle,
            disabled: true
        },
        { separator: true },
        {
            label: `🌍 ${gcCoords}`,
            action: () => copyToClipboard(gcCoords, deps, 'Coordonnées')
        }
    ];

    if (lat !== undefined && lon !== undefined) {
        items.push({
            label: `🔢 ${lat.toFixed(6)}, ${lon.toFixed(6)}`,
            action: () => copyToClipboard(`${lat.toFixed(6)}, ${lon.toFixed(6)}`, deps, 'Coordonnées')
        });
    }

    if (props.pluginName) {
        items.push({
            label: `🧩 Plugin : ${props.pluginName}`,
            disabled: true
        });
    }

    if (props.sourceResultText) {
        items.push({ separator: true });
        items.push({
            label: '📋 Copier le texte du résultat',
            action: () => copyToClipboard(props.sourceResultText as string, deps, 'Texte du résultat')
        });
    }

    // Option de suppression pour les points brute force
    if (props.bruteForceId) {
        items.push({ separator: true });
        items.push({
            label: 'Supprimer ce point',
            icon: '🗑️',
            action: () => {
                window.dispatchEvent(new CustomEvent('geoapp-map-remove-brute-force-point', {
                    detail: { bruteForceId: props.bruteForceId }
                }));
            }
        });
    }

    // Options waypoint pour carte géocache (onAddWaypoint)
    if (deps.callbacks.onAddWaypoint) {
        items.push({ separator: true });
        items.push({
            label: 'Ajouter un waypoint à valider',
            icon: '➕',
            action: () => {
                deps.callbacks.onAddWaypoint!({
                    gcCoords,
                    title: waypointTitle,
                    note: waypointNote
                });
            }
        });
        items.push({
            label: 'Ajouter un waypoint validé',
            icon: '✅',
            action: () => {
                deps.callbacks.onAddWaypoint!({
                    gcCoords,
                    title: waypointTitle,
                    note: waypointNote,
                    autoSave: true
                });
            }
        });
    }

    // Utiliser geocacheId directement depuis les props, ou chercher via gcCode
    const detectedGcCode = props.gcCode || props.gc_code;
    const geocacheIdToUse = props.geocacheId || (detectedGcCode ? deps.geocaches.find(gc => gc.gc_code === detectedGcCode)?.id : undefined);

    // Options waypoint pour carte batch (onAddWaypointFromDetected)
    if (deps.callbacks.onAddWaypointFromDetected && geocacheIdToUse) {
        items.push({ separator: true });
        items.push({
            label: 'Ajouter un waypoint à valider',
            icon: '➕',
            action: () => {
                deps.callbacks.onAddWaypointFromDetected!(geocacheIdToUse, {
                    gcCoords,
                    title: waypointTitle,
                    note: waypointNote
                });
            }
        });
        items.push({
            label: 'Ajouter un waypoint validé',
            icon: '✅',
            action: () => {
                deps.callbacks.onAddWaypointFromDetected!(geocacheIdToUse, {
                    gcCoords,
                    title: waypointTitle,
                    note: waypointNote,
                    autoSave: true
                });
            }
        });
    }

    // Option pour corriger les coordonnées de la géocache
    if (deps.callbacks.onSetDetectedAsCorrectedCoords && geocacheIdToUse) {
        items.push({ separator: true });
        items.push({
            label: 'Corriger les coordonnées de la cache',
            icon: '📍',
            action: () => {
                deps.callbacks.onSetDetectedAsCorrectedCoords!(geocacheIdToUse, gcCoords);
            }
        });
    }

    return items;
}

/** Menu pour géocache normale. */
export function buildGeocacheMenuItems(props: MenuFeatureProperties, deps: MapMenuDeps): ContextMenuItem[] {
    const items: ContextMenuItem[] = [
        {
            label: `📍 ${props.gc_code || 'Cache inconnue'}`,
            disabled: true
        },
        {
            label: props.name || 'Sans nom',
            disabled: true
        },
        { separator: true },
        {
            label: 'Ouvrir la cache',
            icon: '📖',
            action: () => {
                if (props.id !== undefined) {
                    deps.callbacks.openGeocacheDetails(props.id, props.name, props.gc_code);
                }
            }
        },
    ];

    if (deps.onImportAround && props.id !== undefined) {
        const geocacheId = props.id;
        items.push({
            label: 'Importer autour…',
            icon: '📍',
            action: () => {
                deps.onImportAround?.({
                    type: 'geocache_id',
                    geocache_id: geocacheId,
                    gc_code: props.gc_code,
                    name: props.name
                });
            }
        });
    }

    if (deps.onChangeListSelection && props.id !== undefined) {
        const geocacheId = props.id;
        const isListSelected = deps.selectedGeocacheIds.has(geocacheId);
        items.push({ separator: true });
        items.push({
            label: isListSelected ? 'Retirer de la sélection' : 'Sélectionner dans la liste',
            icon: isListSelected ? '⬜' : '☑️',
            action: () => {
                deps.onChangeListSelection?.([geocacheId], 'toggle');
            }
        });
        if (deps.selectedGeocacheIds.size > 0) {
            items.push({
                label: `Vider la sélection (${deps.selectedGeocacheIds.size})`,
                icon: '🧹',
                action: () => {
                    deps.onChangeListSelection?.([], 'clear');
                }
            });
        }
    }

    // Regroupement visuel : réservé aux caches qui ont effectivement
    // des points liés à rassembler.
    const groupGeocacheId = props.id;
    if (groupGeocacheId !== undefined &&
        countLinkedPoints(deps.geocaches.find(gc => gc.id === groupGeocacheId)) > 0) {
        items.push(...buildGroupHighlightMenuItems(
            groupGeocacheId,
            deps.groupHighlights,
            deps.setGroupHighlights
        ));
    }

    return items;
}

/**
 * Menu contextuel par défaut (clic droit hors de toute feature) : copie des
 * coordonnées, import autour du point, ajout de waypoint, sélection de groupe.
 * `groupIds` contient les caches cochables sous le curseur (clic sur un cluster).
 */
export function buildCoordinatesMenuItems(lon: number, lat: number, groupIds: number[], deps: MapMenuDeps): ContextMenuItem[] {
    const gcCoords = formatGeocachingCoordinates(lon, lat);
    const items: ContextMenuItem[] = [
        {
            label: '📍 Coordonnées',
            disabled: true
        },
        { separator: true },
        {
            label: `Format GC: ${gcCoords}`,
            icon: '🌍',
            action: () => {
                copyToClipboard(gcCoords, deps, 'Coordonnées');
            }
        },
        {
            label: `Décimal: ${lat.toFixed(6)}, ${lon.toFixed(6)}`,
            icon: '🔢',
            action: () => {
                copyToClipboard(`${lat.toFixed(6)}, ${lon.toFixed(6)}`, deps, 'Coordonnées');
            }
        },
    ];

    if (deps.onImportAround) {
        items.push({ separator: true });
        items.push({
            label: 'Importer autour de ce point…',
            icon: '📍',
            action: () => {
                deps.onImportAround?.({ type: 'point', lat, lon });
            }
        });
    }

    // Ajouter l'option "Ajouter un waypoint" si le callback est disponible
    if (deps.callbacks.onAddWaypoint) {
        items.push({ separator: true });
        items.push({
            label: 'Ajouter un waypoint',
            icon: '📌',
            action: () => {
                deps.callbacks.onAddWaypoint!({ gcCoords });
            }
        });
    }

    if (deps.onChangeListSelection) {
        // Clic droit sur un cluster : il est écarté plus haut (il ne
        // représente pas une cache), mais on peut cocher tout le groupe.
        if (groupIds.length > 1) {
            const allSelected = groupIds.every(id => deps.selectedGeocacheIds.has(id));
            items.push({ separator: true });
            items.push({
                label: allSelected
                    ? `Retirer les ${groupIds.length} caches du groupe`
                    : `Sélectionner les ${groupIds.length} caches du groupe`,
                icon: allSelected ? '⬜' : '☑️',
                action: () => {
                    requestListSelection(groupIds, deps.selectedGeocacheIds, deps.onChangeListSelection);
                }
            });
        }
        if (deps.selectedGeocacheIds.size > 0) {
            items.push({ separator: true });
            items.push({
                label: `Vider la sélection (${deps.selectedGeocacheIds.size})`,
                icon: '🧹',
                action: () => {
                    deps.onChangeListSelection?.([], 'clear');
                }
            });
        }
    }

    return items;
}
