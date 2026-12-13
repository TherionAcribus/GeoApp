import * as React from 'react';
import { GeocacheFeatureProperties } from './map-geocache-style-sprite';
import { mapBadges } from './map-exploration';
import { formatPosition, readPosition } from '../coordinate-display';

/**
 * Données affichées dans le popup de la carte. `GeocacheFeatureProperties` est
 * enrichi à la volée par le gestionnaire de clic (note, popupNote, friendsNote…).
 */
export type MapPopupData = GeocacheFeatureProperties & {
    note?: string;
    popupNote?: string;
    friendsNote?: string;
    coordinates?: { decimal?: string; formatted?: string };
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

/** Popup d'information affiché sur la carte, sous forme de carte compacte. */
export const MapPopup: React.FC<MapPopupProps> = ({
    data,
    onClose,
    onOpenGeocacheDetails,
    popupRef
}) => {
    /** '' = neutre, 'ok' = Copié, 'fail' = Copie impossible. */
    const [copyState, setCopyState] = React.useState<'' | 'ok' | 'fail'>('');
    const copyTimerRef = React.useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
    /** Version du contenu affiché : une écriture clipboard tardive pour d'anciennes données est ignorée. */
    const copyRequestRef = React.useRef(0);

    React.useEffect(() => () => {
        if (copyTimerRef.current) {
            clearTimeout(copyTimerRef.current);
        }
    }, []);

    // Le retour visuel de la copie est lié au contenu affiché.
    React.useEffect(() => {
        copyRequestRef.current++;
        setCopyState('');
    }, [data]);

    const canOpenPopupGeocache = Boolean(data && data.id > 0 && !data.isWaypoint);
    const isWaypointPopup = Boolean(data && data.isWaypoint);

    const chips = React.useMemo(() => {
        if (!data) {
            return [];
        }
        return mapBadges({
            found: data.found,
            solved: data.solved,
            is_corrected: data.is_corrected,
            status: data.status
        });
    }, [data]);

    const formattedCoords = React.useMemo(() => {
        if (!data) {
            return undefined;
        }
        if (data.coordinates?.formatted) {
            return data.coordinates.formatted;
        }
        const position = readPosition(data.latitude, data.longitude);
        return position ? formatPosition(position, 'dmm') : undefined;
    }, [data]);

    const copyCoords = React.useCallback(async (): Promise<void> => {
        if (!formattedCoords) {
            return;
        }
        const request = ++copyRequestRef.current;
        let ok = false;
        try {
            await navigator.clipboard.writeText(formattedCoords);
            ok = true;
        } catch {
            ok = false;
        }
        // Le popup affiche peut-être déjà un autre point : ne pas y appliquer
        // un retour qui ne concerne plus le contenu visible.
        if (request !== copyRequestRef.current) {
            return;
        }
        setCopyState(ok ? 'ok' : 'fail');
        if (copyTimerRef.current) {
            clearTimeout(copyTimerRef.current);
        }
        copyTimerRef.current = setTimeout(() => setCopyState(''), 1600);
    }, [formattedCoords]);

    return (
        <div
            ref={popupRef}
            className="geoapp-map-popup"
            style={{ display: data ? 'block' : 'none' }}
            onKeyDown={event => {
                if (event.key === 'Escape') {
                    event.stopPropagation();
                    onClose();
                }
            }}
        >
            {data && (
                <div className="geoapp-map-popup__card">
                    <button
                        type="button"
                        onClick={onClose}
                        className="geoapp-map-popup__close"
                        title="Fermer"
                        aria-label="Fermer le popup"
                    >
                        ×
                    </button>

                    {/* Sur-titre : code + type */}
                    <div className="geoapp-map-popup__eyebrow">
                        <span className="geoapp-map-popup__code">{data.gc_code}</span>
                        {data.cache_type && (
                            <span className="geoapp-map-popup__type">
                                {isWaypointPopup && data.waypointType ? data.waypointType : data.cache_type}
                            </span>
                        )}
                    </div>

                    {/* Nom */}
                    {data.name && (
                        <div className="geoapp-map-popup__name">{data.name}</div>
                    )}

                    {/* Pastilles d'état : symbole + texte */}
                    {chips.length > 0 && (
                        <div className="geoapp-map-popup__chips">
                            {chips.map(chip => (
                                <span
                                    key={chip.label}
                                    className="geoapp-map-popup__chip"
                                    style={{ borderColor: chip.color }}
                                >
                                    <span aria-hidden="true" className="geoapp-map-popup__chip-symbol" style={{ backgroundColor: chip.color }}>
                                        {chip.symbol}
                                    </span>
                                    {chip.label}
                                </span>
                            ))}
                        </div>
                    )}

                    {/* Visite GPS : heure, résultat, commentaire */}
                    {data.popupNote && (
                        <div className="geoapp-map-popup__note-line">📟 {data.popupNote}</div>
                    )}

                    {/* Amis ayant logué cette cache (carte des amis) */}
                    {data.friendsNote && (
                        <div className="geoapp-map-popup__note-line">👥 {data.friendsNote}</div>
                    )}

                    {/* D/T */}
                    {(data.difficulty !== undefined || data.terrain !== undefined) && (
                        <div className="geoapp-map-popup__dt">
                            {data.difficulty !== undefined && data.difficulty !== null && (
                                <span>D: {data.difficulty.toFixed(1)}</span>
                            )}
                            {data.terrain !== undefined && data.terrain !== null && (
                                <span>T: {data.terrain.toFixed(1)}</span>
                            )}
                        </div>
                    )}

                    {/* Coordonnées DMM + copie */}
                    {formattedCoords && (
                        <div className="geoapp-map-popup__coords">
                            <code className="geoapp-map-popup__coords-text">{formattedCoords}</code>
                            <button
                                type="button"
                                className="geoapp-map-popup__copy"
                                onClick={() => void copyCoords()}
                                title="Copier les coordonnées"
                                aria-label="Copier les coordonnées"
                            >
                                Copier
                            </button>
                            <span className="geoapp-map-popup__copy-status" role="status">
                                {copyState === 'ok' ? 'Copié ✓' : copyState === 'fail' ? 'Copie impossible' : ''}
                            </span>
                        </div>
                    )}

                    {/* Note du waypoint / valeurs brute force (points détectés) */}
                    {data.note && (
                        <div className="geoapp-map-popup__note">
                            {isWaypointPopup && (
                                <div className="geoapp-map-popup__note-label">📝 Note</div>
                            )}
                            <div className={`geoapp-map-popup__note-body${isWaypointPopup ? '' : ' geoapp-map-popup__note-body--mono'}`}>
                                {data.note}
                            </div>
                        </div>
                    )}

                    {/* Action principale : ouverture de la fiche */}
                    {canOpenPopupGeocache && (
                        <button
                            type="button"
                            className="geo-ui-button geo-ui-button--primary geoapp-map-popup__open"
                            onMouseDown={event => event.stopPropagation()}
                            onClick={event => {
                                event.stopPropagation();
                                onOpenGeocacheDetails(data.id, data.name, data.gc_code);
                            }}
                        >
                            Ouvrir la fiche
                        </button>
                    )}
                </div>
            )}
        </div>
    );
};
