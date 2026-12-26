import * as React from 'react';

import { GlobalNoteDto } from './geocache-notes-types';
import { CATEGORIES, Category, noteKind } from './resolution-notes';
import {
    DEFAULT_GLOBAL_FILTER,
    GlobalNotesFilter,
    GlobalSortOrder,
    HypothesisGlobalFilter,
    SolvedFilter,
    filterGlobalNotes,
    zonesOfNotes,
} from './global-notes-filter';
import { CoordinateClickHandler, renderLogMarkdown } from './log-markdown-renderer';
import { NoteCoordinate } from './note-coordinates';
import { CoordinateMenu } from './note-coordinate-menu';
import { EmptyState, LoadingState } from './state-views';

export interface GlobalNotesViewProps {
    notes: GlobalNoteDto[];
    isLoading: boolean;
    /** Ouvre la fiche de la géocache porteuse de la note. */
    onOpenGeocache: (geocacheId: number, name: string) => void;
    /** Actions coordonnées — la cache concernée est celle de la note, pas forcément la cache courante. */
    onCreateWaypointAtCoordinate: (geocacheId: number, coordinate: NoteCoordinate) => void;
    onSetCorrectedCoordinates: (geocacheId: number, coordinate: NoteCoordinate) => void;
    onRefresh: () => void;
    onExport: () => void;
    onImport: () => void;
}

const SOLVED_FILTERS: ReadonlyArray<{ id: SolvedFilter; label: string }> = [
    { id: 'all', label: 'Tous statuts' },
    { id: 'not_solved', label: 'Non résolues' },
    { id: 'in_progress', label: 'En cours' },
    { id: 'solved', label: 'Résolues' },
];

const HYPOTHESIS_FILTERS: ReadonlyArray<{ id: HypothesisGlobalFilter; label: string }> = [
    { id: 'all', label: 'Tous les états' },
    { id: 'hypothesis', label: 'En cours' },
    { id: 'hypothesis_validated', label: 'Validées' },
    { id: 'hypothesis_rejected', label: 'Écartées' },
];

const SORT_OPTIONS: ReadonlyArray<{ id: GlobalSortOrder; label: string }> = [
    { id: 'updated_desc', label: 'Plus récentes' },
    { id: 'updated_asc', label: 'Plus anciennes' },
    { id: 'cache_name', label: 'Par cache' },
];

function formatRelative(value: string | null | undefined): string {
    if (!value) {
        return '';
    }
    const then = new Date(value).getTime();
    const seconds = Math.max(0, (Date.now() - then) / 1000);
    if (seconds < 3600) {
        return `il y a ${Math.max(1, Math.floor(seconds / 60))} min`;
    }
    if (seconds < 86400) {
        return `il y a ${Math.floor(seconds / 3600)} h`;
    }
    const days = Math.floor(seconds / 86400);
    return days === 1 ? 'il y a 1 jour' : `il y a ${days} jours`;
}

/** Carnet global : toutes les notes, toutes caches — consultation et navigation. */
export function GlobalNotesView(props: GlobalNotesViewProps): React.JSX.Element {
    const [filter, setFilter] = React.useState<GlobalNotesFilter>({ ...DEFAULT_GLOBAL_FILTER });
    const [coordinateMenu, setCoordinateMenu] = React.useState<{ coordinate: NoteCoordinate; geocacheId: number; x: number; y: number } | undefined>(undefined);
    const closeCoordinateMenu = React.useCallback(() => setCoordinateMenu(undefined), []);

    const patch = (partial: Partial<GlobalNotesFilter>): void => setFilter(current => ({ ...current, ...partial }));

    const zones = React.useMemo(() => zonesOfNotes(props.notes), [props.notes]);
    const visibleNotes = React.useMemo(() => filterGlobalNotes(props.notes, filter), [props.notes, filter]);
    const isFiltered = filter.category !== 'all' || filter.zoneId !== undefined || filter.solved !== 'all'
        || filter.hypothesisStatus !== 'all' || filter.query.trim().length > 0;

    if (props.isLoading && props.notes.length === 0) {
        return <LoadingState message='Chargement du carnet global…' />;
    }

    return (
        <div className='geo-carnet-global'>
            <div className='geo-carnet__filters'>
                <label className='geo-carnet__field' htmlFor='global-filter-category'>
                    <span className='geo-carnet__field-label'>Catégorie</span>
                    <select
                        id='global-filter-category'
                        className='geo-carnet__select'
                        value={filter.category}
                        onChange={e => patch({ category: e.target.value as Category | 'all', hypothesisStatus: 'all' })}
                    >
                        <option value='all'>Toutes</option>
                        {CATEGORIES.map(c => <option key={c.id} value={c.id}>{c.label}</option>)}
                    </select>
                </label>
                {filter.category === 'hypothesis' ? (
                    <label className='geo-carnet__field' htmlFor='global-filter-hyp'>
                        <span className='geo-carnet__field-label'>État</span>
                        <select
                            id='global-filter-hyp'
                            className='geo-carnet__select'
                            value={filter.hypothesisStatus}
                            onChange={e => patch({ hypothesisStatus: e.target.value as HypothesisGlobalFilter })}
                        >
                            {HYPOTHESIS_FILTERS.map(f => <option key={f.id} value={f.id}>{f.label}</option>)}
                        </select>
                    </label>
                ) : undefined}
                <label className='geo-carnet__field' htmlFor='global-filter-zone'>
                    <span className='geo-carnet__field-label'>Zone</span>
                    <select
                        id='global-filter-zone'
                        className='geo-carnet__select'
                        value={filter.zoneId ?? 'all'}
                        onChange={e => patch({ zoneId: e.target.value === 'all' ? undefined : Number(e.target.value) })}
                    >
                        <option value='all'>Toutes</option>
                        {zones.map(zone => <option key={zone.id} value={zone.id}>{zone.name}</option>)}
                    </select>
                </label>
                <label className='geo-carnet__field' htmlFor='global-filter-solved'>
                    <span className='geo-carnet__field-label'>Résolution</span>
                    <select
                        id='global-filter-solved'
                        className='geo-carnet__select'
                        value={filter.solved}
                        onChange={e => patch({ solved: e.target.value as SolvedFilter })}
                    >
                        {SOLVED_FILTERS.map(f => <option key={f.id} value={f.id}>{f.label}</option>)}
                    </select>
                </label>
                <label className='geo-carnet__field' htmlFor='global-filter-sort'>
                    <span className='geo-carnet__field-label'>Tri</span>
                    <select
                        id='global-filter-sort'
                        className='geo-carnet__select'
                        value={filter.sort}
                        onChange={e => patch({ sort: e.target.value as GlobalSortOrder })}
                    >
                        {SORT_OPTIONS.map(o => <option key={o.id} value={o.id}>{o.label}</option>)}
                    </select>
                </label>
                <label className='geo-carnet__field geo-carnet__field--grow' htmlFor='global-filter-query'>
                    <span className='geo-carnet__field-label'>Recherche</span>
                    <input
                        id='global-filter-query'
                        className='geo-carnet__input'
                        type='search'
                        placeholder='Note, cache, code GC, zone…'
                        value={filter.query}
                        onChange={e => patch({ query: e.target.value })}
                    />
                </label>
                <button
                    className='geo-carnet__action geo-carnet__action--labelled'
                    onClick={props.onRefresh}
                    disabled={props.isLoading}
                    title='Recharger le carnet global'
                >
                    <span className={`codicon ${props.isLoading ? 'codicon-loading codicon-modifier-spin' : 'codicon-refresh'}`} aria-hidden='true' />
                </button>
                <button
                    className='theia-button secondary'
                    onClick={props.onExport}
                    title='Exporter toutes les notes en JSON (sauvegarde réimportable)'
                    aria-label='Exporter le carnet global'
                >
                    <span className='codicon codicon-export' aria-hidden='true' />
                </button>
                <button
                    className='theia-button secondary'
                    onClick={props.onImport}
                    title='Importer un carnet JSON (export GeoApp) — ajout sans écrasement'
                    aria-label='Importer un carnet'
                >
                    <span className='codicon codicon-cloud-upload' aria-hidden='true' />
                </button>
            </div>

            <div className='geo-carnet-global__count geo-carnet__meta'>
                {visibleNotes.length} note{visibleNotes.length > 1 ? 's' : ''}{isFiltered ? ` (sur ${props.notes.length})` : ''}
            </div>

            {props.notes.length === 0 ? (
                <EmptyState icon='fa-sticky-note' title='Aucune note dans aucune cache' />
            ) : visibleNotes.length === 0 ? (
                <EmptyState icon='fa-filter' title='Aucune note ne correspond aux filtres' />
            ) : (
                <div className='geo-carnet-global__list'>
                    {visibleNotes.map(note => (
                        <GlobalNoteItem
                            key={note.id}
                            note={note}
                            onOpenGeocache={props.onOpenGeocache}
                            onCoordinateClick={(coordinate, event) => {
                                event.stopPropagation();
                                setCoordinateMenu({ coordinate, geocacheId: note.geocache.id, x: event.clientX, y: event.clientY });
                            }}
                        />
                    ))}
                </div>
            )}
            {coordinateMenu ? (
                <CoordinateMenu
                    coordinate={coordinateMenu.coordinate}
                    x={coordinateMenu.x}
                    y={coordinateMenu.y}
                    onCopy={() => {
                        if (typeof navigator !== 'undefined' && navigator.clipboard) {
                            void navigator.clipboard.writeText(coordinateMenu.coordinate.raw).catch(() => undefined);
                        }
                        closeCoordinateMenu();
                    }}
                    onCreateWaypoint={() => { props.onCreateWaypointAtCoordinate(coordinateMenu.geocacheId, coordinateMenu.coordinate); closeCoordinateMenu(); }}
                    onSetCorrected={() => { props.onSetCorrectedCoordinates(coordinateMenu.geocacheId, coordinateMenu.coordinate); closeCoordinateMenu(); }}
                    onClose={closeCoordinateMenu}
                />
            ) : undefined}
        </div>
    );
}

const GlobalNoteItem = React.memo(function GlobalNoteItem(props: {
    note: GlobalNoteDto;
    onOpenGeocache: (geocacheId: number, name: string) => void;
    onCoordinateClick: CoordinateClickHandler;
}): React.JSX.Element {
    const { note } = props;
    const kind = noteKind(note);
    const solvedLabel = note.geocache.solved === 'solved' ? 'Résolue' : note.geocache.solved === 'in_progress' ? 'En cours' : undefined;
    return (
        <article className='geo-carnet-global__item'>
            <header className='geo-carnet-global__item-head'>
                <span className={`geo-carnet__kind-icon codicon ${kind.icon}`} aria-hidden='true' title={kind.label} />
                <span className='geo-carnet__kind-label'>{kind.label}</span>
                <button
                    className='geo-carnet-global__cache-link'
                    title='Ouvrir la fiche de cette géocache'
                    onClick={() => props.onOpenGeocache(note.geocache.id, note.geocache.name)}
                >
                    {note.geocache.gc_code} · {note.geocache.name}
                </button>
                <span className='geo-carnet-global__zone'>{note.geocache.zone_name}</span>
                {solvedLabel ? <span className={`geo-carnet-global__solved geo-carnet-global__solved--${note.geocache.solved}`}>{solvedLabel}</span> : undefined}
                <span className='geo-carnet__meta' title={note.updated_at ?? undefined}>{formatRelative(note.updated_at)}</span>
            </header>
            <div className='geo-carnet__content'>
                {renderLogMarkdown(note.content || '', `global-note-${note.id}`, { onCoordinateClick: props.onCoordinateClick })}
            </div>
        </article>
    );
});
