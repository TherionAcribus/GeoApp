import * as React from 'react';

import { NoteCoordinate } from './note-coordinates';

/** Menu contextuel des coordonnées cliquables : positionné au point de clic,
 * refermé par un clic n'importe où ailleurs (overlay transparent).
 * Partagé entre le carnet d'une géocache et le carnet global. */
export function CoordinateMenu(props: {
    coordinate: NoteCoordinate;
    x: number;
    y: number;
    onCopy: () => void;
    onCreateWaypoint: () => void;
    onSetCorrected: () => void;
    onClose: () => void;
}): React.JSX.Element {
    // Garde le menu dans la fenêtre (largeur ~240px, hauteur ~130px).
    const left = Math.max(4, Math.min(props.x, window.innerWidth - 244));
    const top = Math.max(4, Math.min(props.y, window.innerHeight - 134));
    return (
        <>
            <div
                className='geo-coord-menu-overlay'
                onClick={props.onClose}
                onContextMenu={event => { event.preventDefault(); props.onClose(); }}
            />
            <div className='geo-coord-menu' style={{ left, top }} role='menu'>
                <div className='geo-coord-menu__title'>{props.coordinate.raw}</div>
                <button className='geo-coord-menu__item' role='menuitem' onClick={props.onCopy}>
                    <span className='codicon codicon-copy' aria-hidden='true' /> Copier
                </button>
                <button className='geo-coord-menu__item' role='menuitem' onClick={props.onCreateWaypoint}>
                    <span className='codicon codicon-location' aria-hidden='true' /> Créer un waypoint
                </button>
                <button className='geo-coord-menu__item' role='menuitem' onClick={props.onSetCorrected}>
                    <span className='codicon codicon-target' aria-hidden='true' /> Définir comme coordonnées corrigées
                </button>
            </div>
        </>
    );
}
