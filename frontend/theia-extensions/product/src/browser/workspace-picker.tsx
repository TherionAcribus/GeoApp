/**
 * Sélecteur d'espace de travail : grille 2×3 de presets avec schémas de
 * disposition dessinés en CSS (aucune ressource externe).
 */

import * as React from 'react';
import { PRESETS, PresetId } from './workspace-presets';
import { IconButton } from 'geoapp-ui';

interface WorkspacePickerProps {
    current?: PresetId;
    hasBaseline: boolean;
    onChoose: (id: PresetId) => void;
    onRestore: () => void;
    onDismiss: () => void;
}

/** Petite maquette de la disposition : trois zones, celle(s) mise en valeur en teal. */
function PresetSchematic({ id }: { id: PresetId }): React.ReactElement {
    switch (id) {
        case 'explore':
            return (
                <span className='geoapp-ws-schema' aria-hidden='true'>
                    <span className='geoapp-ws-schema__side' />
                    <span className='geoapp-ws-schema__main geoapp-ws-schema__main--accent' />
                    <span className='geoapp-ws-schema__side geoapp-ws-schema__side--accent' />
                </span>
            );
        case 'solve':
            return (
                <span className='geoapp-ws-schema' aria-hidden='true'>
                    <span className='geoapp-ws-schema__side geoapp-ws-schema__side--accent geoapp-ws-schema__side--split' />
                    <span className='geoapp-ws-schema__main' />
                    <span className='geoapp-ws-schema__side geoapp-ws-schema__side--accent' />
                </span>
            );
        case 'ai':
            return (
                <span className='geoapp-ws-schema' aria-hidden='true'>
                    <span className='geoapp-ws-schema__side' />
                    <span className='geoapp-ws-schema__main' />
                    <span className='geoapp-ws-schema__side geoapp-ws-schema__side--accent' />
                </span>
            );
        case 'outing':
            return (
                <span className='geoapp-ws-schema' aria-hidden='true'>
                    <span className='geoapp-ws-schema__side' />
                    <span className='geoapp-ws-schema__col'>
                        <span className='geoapp-ws-schema__main geoapp-ws-schema__main--accent' />
                        <span className='geoapp-ws-schema__bottom geoapp-ws-schema__bottom--accent' />
                    </span>
                    <span className='geoapp-ws-schema__side geoapp-ws-schema__side--split' />
                </span>
            );
        case 'data':
            return (
                <span className='geoapp-ws-schema' aria-hidden='true'>
                    <span className='geoapp-ws-schema__side' />
                    <span className='geoapp-ws-schema__main geoapp-ws-schema__main--accent geoapp-ws-schema__main--rows' />
                    <span className='geoapp-ws-schema__side geoapp-ws-schema__side--accent' />
                </span>
            );
        case 'focus':
            return (
                <span className='geoapp-ws-schema' aria-hidden='true'>
                    <span className='geoapp-ws-schema__main geoapp-ws-schema__main--full geoapp-ws-schema__main--accent' />
                </span>
            );
    }
}

export function WorkspacePicker({ current, hasBaseline, onChoose, onRestore, onDismiss }: WorkspacePickerProps): React.ReactElement {
    const onGridKeyDown = (event: React.KeyboardEvent<HTMLElement>): void => {
        const target = event.target as HTMLElement;
        if (target.tagName !== 'BUTTON') {
            return;
        }
        const cards = Array.from(event.currentTarget.querySelectorAll<HTMLElement>('.geoapp-ws__card'));
        const index = cards.indexOf(target);
        if (index < 0) {
            return;
        }
        // Nombre de colonnes réel : deux premières cartes alignées => 2 colonnes.
        const columns = cards.length > 1 && cards[1].offsetTop === cards[0].offsetTop ? 2 : 1;
        let next = -1;
        switch (event.key) {
            case 'ArrowLeft': next = index - 1; break;
            case 'ArrowRight': next = index + 1; break;
            case 'ArrowUp': next = index - columns; break;
            case 'ArrowDown': next = index + columns; break;
            case 'Home': next = 0; break;
            case 'End': next = cards.length - 1; break;
            default: return;
        }
        if (next < 0 || next >= cards.length) {
            return;
        }
        event.preventDefault();
        event.stopPropagation();
        cards[next].focus();
    };
    return (
        <div className='geoapp-ws' role='presentation'>
            <div className='geoapp-ws__header'>
                <span className='geoapp-ws__title'>Espaces de travail</span>
                <IconButton icon='codicon-close' label='Fermer' onClick={onDismiss} />
            </div>
            <div className='geoapp-ws__grid' role='group' aria-label='Espaces de travail' onKeyDown={onGridKeyDown}>
                {PRESETS.map(p => {
                    const active = current === p.id;
                    return (
                        <button
                            key={p.id}
                            type='button'
                            aria-pressed={active}
                            autoFocus={active || (!current && p.id === 'explore')}
                            className={`geoapp-ws__card${active ? ' geoapp-ws__card--active' : ''}`}
                            onClick={() => onChoose(p.id)}
                            title={p.description}
                        >
                            <PresetSchematic id={p.id} />
                            <span className='geoapp-ws__card-label'>
                                <span aria-hidden='true' className={`codicon codicon-${p.icon}`} />
                                {p.label}
                                {active && <span className='codicon codicon-check geoapp-ws__card-check' aria-hidden='true' />}
                            </span>
                            <span className='geoapp-ws__card-desc'>{p.description}</span>
                        </button>
                    );
                })}
            </div>
            <div className='geoapp-ws__footer'>
                {hasBaseline ? (
                    <button type='button' className='geoapp-ws__restore theia-button secondary' onClick={onRestore}>
                        Restaurer ma disposition
                        <span className='geoapp-ws__shortcut'>Ctrl+Alt+Maj+R</span>
                    </button>
                ) : (
                    <span className='geoapp-ws__footer-hint'>La disposition de départ est conservée pendant cette session.</span>
                )}
            </div>
        </div>
    );
}
