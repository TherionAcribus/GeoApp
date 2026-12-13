/**
 * Contrôles du journal de la géocache : bandeau de faits calculés sur les logs
 * chargés, recherche plein texte locale et filtres par famille.
 *
 * Aucun chiffre n'est extrapolé aux logs non chargés : le bandeau dit
 * explicitement « N logs chargés sur M en local ».
 */
import * as React from 'react';
import { IconButton, SearchInput } from 'geoapp-ui';
import { JournalFilter, JournalSummary } from './log-journal';

export interface LogJournalControlsProps {
    summary: JournalSummary;
    /** Logs stockés en local pour cette géocache (périmètre du scope courant). */
    storedCount: number;
    /** Libellé du scope serveur actif : 'Tous les logs', 'Amis', 'Mes logs'. */
    scopeLabel: string;
    query: string;
    onQueryChange: (query: string) => void;
    filter: JournalFilter;
    onFilterChange: (filter: JournalFilter) => void;
    filteredCount: number;
}

const FILTERS: Array<{ id: JournalFilter; label: string; title: string; count: (s: JournalSummary) => number }> = [
    { id: 'all', label: 'Tous', title: 'Tous les logs chargés', count: s => s.loadedCount },
    { id: 'found', label: 'Trouvées', title: 'Logs de trouvaille (Found, Attended, Webcam)', count: s => s.foundCount },
    { id: 'dnf', label: 'DNF', title: 'Logs « pas trouvée »', count: s => s.dnfCount },
    { id: 'note', label: 'Notes', title: 'Notes sans tentative', count: s => s.noteCount },
    { id: 'maintenance', label: 'Entretien', title: 'Demandes d\'entretien et entretiens du propriétaire', count: s => s.maintenanceCount },
    { id: 'owner', label: 'Propriétaire', title: 'Logs écrits par le propriétaire de la cache', count: s => s.ownerCount },
    { id: 'photos', label: 'Photos', title: 'Logs avec photos jointes', count: s => s.photosCount },
];

const shortDate = (s: string): string =>
    Number.isNaN(Date.parse(s)) ? 'Date inconnue' : new Date(s).toLocaleDateString('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' });

export const LogJournalControls: React.FC<LogJournalControlsProps> = ({
    summary, storedCount, scopeLabel, query, onQueryChange, filter, onFilterChange, filteredCount
}) => {
    const narrowed = filter !== 'all' || query.trim() !== '';
    return (
        <div className='geo-log-journal'>
            {/* Faits sur les logs chargés — des constats, pas un score.
                <details> : replié par défaut, la liste garde la priorité sur
                les panneaux étroits. */}
            <details className='geo-log-journal__health' aria-label='Activité de la géocache'>
                <summary className='geo-log-journal__scope'>
                    Activité · {scopeLabel} · {summary.loadedCount} log{summary.loadedCount > 1 ? 's' : ''} chargé
                    {summary.loadedCount > 1 ? 's' : ''} sur {storedCount} en local
                </summary>
                <div className='geo-log-journal__facts'>
                    {summary.latestFound && (
                        <span className='geo-log-journal__fact'>
                            Dernière trouvaille : {shortDate(summary.latestFound)}
                        </span>
                    )}
                    {summary.latestDnf && (
                        <span className='geo-log-journal__fact'>
                            Dernier DNF : {shortDate(summary.latestDnf)}
                        </span>
                    )}
                    {summary.consecutiveDnf > 0 && (
                        <span className='geo-log-journal__fact'>
                            {summary.consecutiveDnf} DNF de suite parmi les tentatives
                        </span>
                    )}
                    {summary.latestMaintenanceRequest && (
                        <span className='geo-log-journal__fact'>
                            Entretien demandé le {shortDate(summary.latestMaintenanceRequest)}
                        </span>
                    )}
                    {summary.latestArchiveRequest && (
                        <span className='geo-log-journal__fact'>
                            Archivage demandé le {shortDate(summary.latestArchiveRequest)}
                        </span>
                    )}
                    {summary.latestOwnerMaintenance && (
                        <span className='geo-log-journal__fact'>
                            Entretien du propriétaire le {shortDate(summary.latestOwnerMaintenance)}
                        </span>
                    )}
                    {summary.friendFinders > 0 && (
                        <span className='geo-log-journal__fact'>
                            {summary.friendFinders} ami{summary.friendFinders > 1 ? 's' : ''}
                            {' '}{summary.friendFinders > 1 ? 'ont' : 'a'} signalé une découverte
                        </span>
                    )}
                </div>
            </details>

            <SearchInput
                label='Rechercher dans les logs'
                placeholder='Auteur, texte…'
                value={query}
                onChange={e => onQueryChange((e.target as HTMLInputElement).value)}
                className='geo-log-journal__search'
            />

            <div className='geo-log-journal__filters' role='group' aria-label='Filtrer les logs'>
                {FILTERS.map(f => {
                    const count = f.count(summary);
                    return (
                        <button
                            key={f.id}
                            type='button'
                            className={`geo-log-journal__filter${filter === f.id ? ' geo-log-journal__filter--active' : ''}`}
                            aria-pressed={filter === f.id}
                            title={f.title}
                            onClick={() => onFilterChange(f.id)}
                        >
                            {f.label} ({count})
                        </button>
                    );
                })}
            </div>

            {narrowed && (
                <div className='geo-log-journal__result' role='status'>
                    {filteredCount === 0
                        ? 'Aucun log chargé ne correspond'
                        : `${filteredCount} log${filteredCount > 1 ? 's' : ''} sur ${summary.loadedCount}`}
                    <IconButton
                        icon='codicon-clear-all'
                        label='Effacer les filtres'
                        title='Effacer les filtres'
                        onClick={() => { onQueryChange(''); onFilterChange('all'); }}
                    />
                </div>
            )}
        </div>
    );
};
