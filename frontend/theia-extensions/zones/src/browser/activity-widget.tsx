import * as React from 'react';
import { injectable } from '@theia/core/shared/inversify';
import { Message } from '@theia/core/shared/@lumino/messaging';
import { ReactWidget } from '@theia/core/lib/browser/widgets/react-widget';
import { Activity, activities } from './activity-store';
import { EmptyState, Button } from 'geoapp-ui';

import '../../src/browser/style/activity.css';

type FilterTab = 'all' | 'running' | 'attention';

const STATUS_LABEL: Record<Activity['status'], string> = {
    running: 'En cours',
    success: 'Terminée',
    warning: 'À vérifier',
    error: 'En erreur',
    cancelled: 'Annulée',
};

const STATUS_ICON: Record<Activity['status'], string> = {
    running: 'codicon-sync',
    success: 'codicon-check',
    warning: 'codicon-warning',
    error: 'codicon-error',
    cancelled: 'codicon-circle-slash',
};

function formatTime(timestamp: number): string {
    return new Date(timestamp).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

@injectable()
export class ActivityWidget extends ReactWidget {
    static readonly ID = 'geoapp.tasks';

    private filter: FilterTab = 'all';

    constructor() {
        super();
        this.id = ActivityWidget.ID;
        this.title.closable = true;
        this.title.label = 'Centre de tâches';
        this.title.caption = 'Centre de tâches';
        this.title.iconClass = 'codicon codicon-checklist';
        this.addClass('geoapp-activity-widget');
        this.toDispose.push(activities.onChange(() => this.update()));
    }

    protected onActivateRequest(msg: Message): void {
        super.onActivateRequest(msg);
        const active = this.node.querySelector<HTMLElement>('.geoapp-activity__tab--active')
            ?? this.node.querySelector<HTMLElement>('.geoapp-activity__tab');
        active?.focus();
    }

    private filtered(): readonly Activity[] {
        const entries = activities.entries;
        switch (this.filter) {
            case 'running': return entries.filter(a => a.status === 'running');
            case 'attention': return entries.filter(a => a.status === 'warning' || a.status === 'error');
            default: return entries;
        }
    }

    protected render(): React.ReactNode {
        const entries = activities.entries;
        const running = entries.filter(a => a.status === 'running').length;
        const attention = entries.filter(a => a.status === 'warning' || a.status === 'error').length;
        const finished = entries.length - running;
        const items = this.filtered();

        return (
            <div className='geoapp-activity'>
                <div className='geoapp-activity__tabs' role='group' aria-label='Filtrer les tâches'>
                    {([
                        ['all', `Toutes (${entries.length})`],
                        ['running', `En cours (${running})`],
                        ['attention', `À vérifier (${attention})`],
                    ] as Array<[FilterTab, string]>).map(([id, label]) => (
                        <button
                            key={id}
                            type='button'
                            aria-pressed={this.filter === id}
                            className={`geoapp-activity__tab geoapp-activity__tab--${id}${this.filter === id ? ' geoapp-activity__tab--active' : ''}`}
                            onClick={() => { this.filter = id; this.update(); }}
                        >{label}</button>
                    ))}
                    {finished > 0 && (
                        <Button
                            variant='ghost'
                            className='geoapp-activity__clear'
                            onClick={() => activities.clearFinished()}
                        >Effacer l’historique</Button>
                    )}
                </div>

                {items.length === 0 ? (
                    <EmptyState
                        icon='codicon-checklist'
                        title={this.filter === 'running' ? 'Aucune tâche en cours' : this.filter === 'attention' ? 'Rien à vérifier' : 'Aucune tâche'}
                        description={this.filter === 'all' ? 'Les imports, actualisations et traitements par lots apparaîtront ici.' : 'Modifiez le filtre pour voir les autres tâches.'}
                    />
                ) : (
                    <ul className='geoapp-activity__list'>
                        {items.map(a => this.renderEntry(a))}
                    </ul>
                )}
            </div>
        );
    }

    private renderEntry(a: Activity): React.ReactNode {
        const pct = a.status === 'running' ? a.progress : undefined;
        return (
            <li key={a.id} className={`geoapp-activity__item geoapp-activity__item--${a.status}`}>
                <div className='geoapp-activity__row'>
                    <span
                        className={`geoapp-activity__icon codicon ${STATUS_ICON[a.status]}${a.status === 'running' && pct === undefined ? ' geoapp-activity__icon--spin' : ''}`}
                        aria-hidden='true'
                    />
                    <div className='geoapp-activity__main'>
                        <div className='geoapp-activity__title-row'>
                            <span className='geoapp-activity__title'>{a.title}</span>
                            {a.context && <span className='geoapp-activity__context'>{a.context}</span>}
                            <span className='geoapp-activity__time'>{formatTime(a.started)}{a.ended ? ` → ${formatTime(a.ended)}` : ''}</span>
                        </div>
                        {(a.detail || a.status === 'running') && (
                            <div className='geoapp-activity__detail'>
                                {a.status === 'running' && (
                                    <progress
                                        className='geoapp-activity__progress'
                                        aria-label={`Progression : ${a.title}`}
                                        value={pct}
                                        max={100}
                                    />
                                )}
                                {pct !== undefined && <span className='geoapp-activity__pct'>{Math.round(pct)} %</span>}
                                {a.detail && <span className='geoapp-activity__detail-text'>{a.detail}</span>}
                            </div>
                        )}
                    </div>
                    {a.status === 'running' && a.cancel && (
                        <button
                            type='button'
                            className='geoapp-activity__cancel theia-button secondary'
                            disabled={a.cancelling}
                            title={a.cancelling ? 'Annulation demandée…' : 'Annuler cette tâche'}
                            onClick={() => activities.requestCancel(a.id)}
                        >{a.cancelling ? 'Annulation…' : 'Annuler'}</button>
                    )}
                    <span className={`geoapp-activity__status geoapp-activity__status--${a.status}`}>
                        {a.cancelling ? 'Annulation…' : STATUS_LABEL[a.status]}
                    </span>
                </div>
            </li>
        );
    }
}
