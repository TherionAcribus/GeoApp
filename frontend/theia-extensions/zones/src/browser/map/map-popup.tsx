import * as React from 'react';
import { GeocacheFeatureProperties } from './map-geocache-style-sprite';

/**
 * Données affichées dans le popup de la carte. `GeocacheFeatureProperties` est
 * enrichi à la volée par le gestionnaire de clic (note, popupNote, friendsNote…).
 */
export type MapPopupData = GeocacheFeatureProperties & {
    note?: string;
    popupNote?: string;
    friendsNote?: string;
};

export interface MapPopupProps {
    data: MapPopupData | null;
    /** Fermeture du popup (réinitialise aussi l'overlay OpenLayers). */
    onClose: () => void;
    /** Ouverture des détails de la géocache (clic sur le titre). */
    onOpenGeocacheDetails: (geocacheId: number, geocacheName?: string, gcCode?: string) => void;
    /**
     * Le `div` racine sert d'élément à l'`Overlay` OpenLayers : la ref est passée
     * explicitement et doit être attachée à cet élément.
     */
    popupRef: React.RefObject<HTMLDivElement>;
}

/** Popup d'information affiché sur la carte. */
export const MapPopup: React.FC<MapPopupProps> = ({
    data,
    onClose,
    onOpenGeocacheDetails,
    popupRef
}) => {
    const canOpenPopupGeocache = Boolean(data && data.id > 0 && !data.isWaypoint);
    /**
     * Le bloc « note » sert deux usages : la note d'un waypoint (de la prose, qu'on
     * rend dans la police courante et sous un intitulé) et les valeurs d'un point
     * détecté en brute force (des colonnes alignées, qui exigent une chasse fixe).
     */
    const isWaypointPopup = Boolean(data && data.isWaypoint);

    return (
        <div
            ref={popupRef}
            style={{
                display: data ? 'block' : 'none',
                position: 'absolute',
                background: 'var(--theia-editor-background)',
                border: '2px solid var(--theia-focusBorder)',
                borderRadius: '4px',
                padding: '12px',
                minWidth: '220px',
                boxShadow: '0 3px 14px rgba(0,0,0,0.4)',
                pointerEvents: 'auto'
            }}
        >
            {data && (
                <div style={{ color: 'var(--theia-foreground)' }}>
                    {/* Bouton fermer */}
                    <button
                        onClick={onClose}
                        style={{
                            position: 'absolute',
                            top: '4px',
                            right: '4px',
                            background: 'transparent',
                            border: 'none',
                            color: 'var(--theia-descriptionForeground)',
                            fontSize: '16px',
                            cursor: 'pointer',
                            padding: '4px 8px',
                            lineHeight: '1'
                        }}
                        title="Fermer"
                    >
                        ×
                    </button>

                    {/* Titre : GC + nom */}
                    {canOpenPopupGeocache ? (
                        <button
                            type="button"
                            onMouseDown={(event) => {
                                event.stopPropagation();
                            }}
                            onClick={(event) => {
                                event.stopPropagation();
                                onOpenGeocacheDetails(data.id, data.name, data.gc_code);
                            }}
                            style={{
                                all: 'unset',
                                display: 'block',
                                fontWeight: 'bold',
                                fontSize: '14px',
                                marginBottom: '6px',
                                color: 'var(--theia-textLink-foreground)',
                                cursor: 'pointer'
                            }}
                            title="Ouvrir la cache"
                        >
                            {data.gc_code}
                            {data.name ? ` - ${data.name}` : ''}
                        </button>
                    ) : (
                        <div style={{
                            fontWeight: 'bold',
                            fontSize: '14px',
                            marginBottom: '6px',
                            color: 'var(--theia-textLink-foreground)'
                        }}>
                            {data.gc_code}
                            {data.name ? ` - ${data.name}` : ''}
                        </div>
                    )}

                    {/* Visite GPS : heure, résultat, commentaire */}
                    {data.popupNote && (
                        <div style={{
                            fontSize: '11px',
                            color: 'var(--theia-foreground)',
                            marginTop: '2px',
                            marginBottom: '2px',
                            whiteSpace: 'pre-wrap'
                        }}>
                            📟 {data.popupNote}
                        </div>
                    )}

                    {/* Amis ayant logué cette cache (carte des amis) */}
                    {data.friendsNote && (
                        <div style={{
                            fontSize: '11px',
                            color: 'var(--theia-foreground)',
                            marginTop: '2px',
                            marginBottom: '2px'
                        }}>
                            👥 {data.friendsNote}
                        </div>
                    )}

                    {/* D/T */}
                    <div style={{
                        fontSize: '12px',
                        color: 'var(--theia-descriptionForeground)',
                        marginTop: '4px',
                        display: 'flex',
                        gap: '12px'
                    }}>
                        {data.difficulty !== undefined && (
                            <span>D: {data.difficulty.toFixed(1)}</span>
                        )}
                        {data.terrain !== undefined && (
                            <span>T: {data.terrain.toFixed(1)}</span>
                        )}
                    </div>

                    {/* Type / info complémentaire */}
                    <div style={{
                        fontSize: '11px',
                        color: 'var(--theia-descriptionForeground)',
                        marginTop: '6px',
                        fontStyle: 'italic'
                    }}>
                        {data.cache_type}
                    </div>

                    {/* Note du waypoint / valeurs brute force (pour les points détectés) */}
                    {data.note && (
                        <div style={{ marginTop: '8px' }}>
                            {isWaypointPopup && (
                                <div style={{
                                    fontSize: '10px',
                                    textTransform: 'uppercase',
                                    letterSpacing: '0.04em',
                                    color: 'var(--theia-descriptionForeground)',
                                    marginBottom: '3px'
                                }}>
                                    📝 Note
                                </div>
                            )}
                            <div style={{
                                fontSize: '11px',
                                color: 'var(--theia-foreground)',
                                padding: '6px 8px',
                                backgroundColor: 'var(--theia-input-background)',
                                borderRadius: '3px',
                                whiteSpace: 'pre-wrap',
                                fontFamily: isWaypointPopup ? undefined : 'var(--theia-code-font-family)',
                                lineHeight: '1.4',
                                maxHeight: '160px',
                                overflowY: 'auto'
                            }}>
                                {data.note}
                            </div>
                        </div>
                    )}
                </div>
            )}
        </div>
    );
};
