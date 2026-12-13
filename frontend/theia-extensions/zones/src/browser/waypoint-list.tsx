import * as React from 'react';
import { MessageService } from '@theia/core';
import { Button, IconButton } from 'geoapp-ui';
import '../../src/browser/style/waypoint-list.css';
import type { GeocacheDto, GeocacheWaypoint } from './geocache-details-types';
import { formatPosition } from './coordinate-display';
import type { MapSearchTarget } from './map/map-geocoding';
import {
    formatWaypointDistance,
    waypointDistanceKm,
    waypointDistanceReference,
    waypointFormula,
    waypointGroup,
    waypointPosition,
    waypointTarget,
    waypointTypeLabel,
    type WaypointGroup
} from './waypoint-display';

export type WaypointPendingAction = { waypointId: number; action: 'delete' | 'push' | 'correct' } | null;

export interface WaypointListViewProps {
    waypoints: GeocacheWaypoint[];
    geocacheData?: GeocacheDto;
    editingId: number | 'new' | null;
    pendingAction: WaypointPendingAction;
    editFormPanel?: React.ReactNode;
    isEditingExistingRow: boolean;
    messages: MessageService;
    onShowTarget: (target: MapSearchTarget) => Promise<void>;
    onSolveFormula: (formula: string) => Promise<void>;
    onAddToNotebook: (excerpt: string) => void;
    startEdit: (waypoint?: GeocacheWaypoint) => void;
    setAsCorrectedCoords: (waypoint: GeocacheWaypoint) => void;
    openRowMenu: (event: React.MouseEvent<HTMLButtonElement>, waypointId: number) => void;
    rowMenuOpenId?: number;
}

const GROUP_ICONS: Record<WaypointGroup, string> = {
    parking: 'codicon codicon-traffic-light',
    stage: 'codicon codicon-milestone',
    finale: 'codicon codicon-flag',
    personal: 'codicon codicon-person',
    autres: 'codicon codicon-location'
};

const TYPE_ICONS: Record<string, string> = {
    trailhead: 'codicon codicon-sign-in',
    'reference point': 'codicon codicon-bookmark'
};

const unaccent = (s: string): string =>
    s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

function rowIcon(w: GeocacheWaypoint): string {
    return TYPE_ICONS[unaccent((w.type ?? '').trim())] ?? GROUP_ICONS[waypointGroup(w.type)];
}

const FILTER_ORDER: Array<{ group: WaypointGroup; plural: string }> = [
    { group: 'parking', plural: 'Parkings' },
    { group: 'stage', plural: 'Étapes' },
    { group: 'finale', plural: 'Finales' },
    { group: 'personal', plural: 'Personnels' },
    { group: 'autres', plural: 'Autres' }
];

function notebookExcerpt(w: GeocacheWaypoint): string {
    const cell = coordsCell(w);
    const name = [w.prefix, w.name].filter(Boolean).join(' — ') || 'Waypoint';
    const head = [name, cell.kind !== 'empty' ? cell.text : ''].filter(Boolean).join(' — ');
    const note = (w.note_override ?? w.note ?? '').trim();
    // La note qui EST la formule ne se répète pas.
    return note && note !== cell.text ? `${head}\n${note}` : head;
}

function coordsCell(w: GeocacheWaypoint): { kind: 'position' | 'formula' | 'invalid' | 'empty'; text: string; dmm?: string; raw?: string } {
    const position = waypointPosition(w);
    if (position) {
        // Afficher (et copier) le raw réel quand il existe ; le DMM sinon —
        // pas de doublon qui ne diffère que par des apostrophes.
        const raw = w.gc_coords?.trim();
        return { kind: 'position', text: raw || formatPosition(position, 'dmm'), dmm: raw ? formatPosition(position, 'dmm') : undefined };
    }
    const formula = waypointFormula(w);
    if (formula) {
        return { kind: 'formula', text: formula };
    }
    const raw = w.gc_coords?.trim();
    if (raw) {
        return { kind: 'invalid', text: raw };
    }
    return { kind: 'empty', text: 'À déterminer' };
}

export const WaypointListView: React.FC<WaypointListViewProps> = (props) => {
    const { waypoints, geocacheData, editingId, pendingAction, editFormPanel, isEditingExistingRow } = props;
    const [filter, setFilter] = React.useState<WaypointGroup | 'all'>('all');
    const [noteOpen, setNoteOpen] = React.useState<Record<number, boolean>>({});
    const [copiedId, setCopiedId] = React.useState<string | null>(null);
    const copyTimerRef = React.useRef<number | undefined>(undefined);
    React.useEffect(() => () => window.clearTimeout(copyTimerRef.current), []);

    const counts = React.useMemo(() => {
        const c = new Map<WaypointGroup, number>();
        for (const w of waypoints) {
            const g = waypointGroup(w.type);
            c.set(g, (c.get(g) ?? 0) + 1);
        }
        return c;
    }, [waypoints]);

    const filtered = React.useMemo(
        () => waypoints.filter(w => filter === 'all' || waypointGroup(w.type) === filter),
        [waypoints, filter]
    );
    const editingFilteredOut = isEditingExistingRow && typeof editingId === 'number'
        && !filtered.some(w => w.id === editingId);

    const mappable = React.useMemo(
        () => filtered.map(w => ({ w, position: waypointPosition(w) })).filter((p): p is { w: GeocacheWaypoint; position: { lat: number; lon: number } } => !!p.position),
        [filtered]
    );

    const distanceRef = geocacheData ? waypointDistanceReference(geocacheData) : undefined;

    const showAllOnMap = (): void => {
        const target = waypointTarget(mappable);
        if (target) {
            void props.onShowTarget(target).catch(() => props.messages.error('Carte GeoApp indisponible'));
        }
    };

    const copyText = async (key: string, text: string, what: string): Promise<void> => {
        try {
            await navigator.clipboard.writeText(text);
            setCopiedId(key);
            window.clearTimeout(copyTimerRef.current);
            copyTimerRef.current = window.setTimeout(() => setCopiedId(c => (c === key ? null : c)), 1600);
        } catch {
            props.messages.error(`${what} — copie impossible`);
        }
    };

    const busy = pendingAction !== null || editingId !== null;

    const row = (w: GeocacheWaypoint, i: number) => {
        const group = waypointGroup(w.type);
        const cell = coordsCell(w);
        const position = waypointPosition(w);
        const formula = waypointFormula(w);
        const note = (w.note_override ?? w.note ?? '').trim();
        const expanded = w.id !== undefined ? noteOpen[w.id] : false;
        const noteLong = note.length > 90 || note.includes('\n');
        const rowPending = w.id && pendingAction?.waypointId === w.id ? pendingAction.action : null;
        const isRowBusy = rowPending !== null;
        const isGlobalBusy = busy && !isRowBusy;
        const distance = position && geocacheData ? waypointDistanceKm(geocacheData, position) : undefined;
        const correctedUsable = !!w.gc_coords?.trim() && !!position;
        const key = w.id ?? `idx-${i}`;
        const isEditedRow = isEditingExistingRow && w.id === editingId;

        const singleTarget = (): void => {
            if (position) {
                void props.onShowTarget({
                    latitude: position.lat,
                    longitude: position.lon,
                    label: [w.prefix, w.name].filter(Boolean).join(' · ') || 'Waypoint'
                }).catch(() => props.messages.error('Carte GeoApp indisponible'));
            }
        };

        const cellTitle = cell.kind === 'formula' ? `Formule à résoudre : ${cell.text}`
            : cell.kind === 'invalid' ? `Coordonnées invalides : ${cell.text}`
            : cell.dmm ?? cell.text;

        return (
            <li key={key} className='geo-waypoint' data-waypoint-id={w.id}>
                <div className='geo-waypoint__head'>
                    <span className={`geo-waypoint__icon ${rowIcon(w)}`} aria-hidden='true' />
                    <span className='geo-waypoint__type'>{waypointTypeLabel(w)}</span>
                    <span className='geo-waypoint__name'>
                        {w.prefix ? <span className='geo-waypoint__prefix'>{w.prefix}</span> : undefined}
                        {w.name || ''}
                    </span>
                    {distance !== undefined ? (
                        <span className='geo-waypoint__distance' title={distanceRef?.label}>{formatWaypointDistance(distance)}</span>
                    ) : undefined}
                </div>

                <div className={`geo-waypoint__coords geo-waypoint__coords--${cell.kind}`} title={cellTitle}>
                    {cell.kind === 'formula' ? <span className='geo-waypoint__flag'>Formule à résoudre — </span> : undefined}
                    {cell.kind === 'invalid' ? <span className='geo-waypoint__flag geo-waypoint__flag--error'>Coordonnées invalides — </span> : undefined}
                    <code>{cell.text}</code>
                </div>

                {note ? (
                    <div className='geo-waypoint__note'>
                        {noteLong && w.id !== undefined ? (
                            <button
                                className='geo-waypoint__note-toggle'
                                aria-expanded={!!expanded}
                                onClick={() => setNoteOpen(s => ({ ...s, [w.id!]: !s[w.id!] }))}
                            >
                                <span className={`codicon ${expanded ? 'codicon-chevron-down' : 'codicon-chevron-right'}`} aria-hidden='true' />
                                Note
                            </button>
                        ) : undefined}
                        {(!noteLong || expanded || w.id === undefined) ? <span className='geo-waypoint__note-text'>{note}</span> : undefined}
                    </div>
                ) : undefined}

                <div className='geo-waypoint__actions'>
                    {cell.kind !== 'empty' ? (
                        <IconButton
                            icon={copiedId === `c-${key}` ? 'codicon-check' : 'codicon-copy'}
                            label={cell.kind === 'formula' ? 'Copier la formule' : 'Copier les coordonnées'}
                            onClick={() => void copyText(`c-${key}`, cell.text, cell.kind === 'formula' ? 'Formule' : 'Coordonnées')}
                            disabled={isGlobalBusy}
                        />
                    ) : undefined}
                    {copiedId === `c-${key}` ? <span role='status' className='geo-waypoint__copied-status'>Copié</span> : undefined}
                    {position ? (
                        <IconButton icon='codicon-location' label='Voir sur la carte' onClick={singleTarget} disabled={isGlobalBusy} />
                    ) : undefined}
                    {formula ? (
                        <Button variant='secondary' className='geo-waypoint__solve' onClick={() => void props.onSolveFormula(formula)} disabled={isGlobalBusy}>
                            Résoudre
                        </Button>
                    ) : undefined}
                    <IconButton
                        icon='codicon-book'
                        label='Carnet'
                        onClick={() => props.onAddToNotebook(notebookExcerpt(w))}
                        disabled={isGlobalBusy}
                    />
                    <IconButton
                        icon='codicon-edit'
                        label='Éditer'
                        onClick={() => props.startEdit(w)}
                        disabled={!w.id || isRowBusy || isGlobalBusy}
                    />
                    <IconButton
                        icon={rowPending === 'correct' ? 'codicon-loading codicon-modifier-spin' : 'codicon-target'}
                        label={correctedUsable ? 'Utiliser comme coordonnées corrigées' : 'Indisponible : coordonnées non résolues'}
                        onClick={() => { if (correctedUsable) { props.setAsCorrectedCoords(w); } }}
                        disabled={!correctedUsable || !w.id || isRowBusy || isGlobalBusy}
                    />
                    <button
                        type='button'
                        className='geo-ui-button geo-ui-button--ghost'
                        onClick={(e) => { if (w.id) { props.openRowMenu(e, w.id); } }}
                        disabled={!w.id || isRowBusy || isGlobalBusy}
                        title={rowPending === 'push' ? 'Envoi vers Geocaching.com en cours…'
                            : rowPending === 'delete' ? 'Suppression en cours…'
                            : "Plus d'actions : dupliquer, envoyer vers Geocaching.com, supprimer"}
                        aria-label="Plus d'actions"
                        aria-haspopup='menu'
                        aria-expanded={props.rowMenuOpenId === w.id}
                    >
                        {rowPending === 'push' || rowPending === 'delete'
                            ? <span className='codicon codicon-loading codicon-modifier-spin' aria-hidden='true' />
                            : <span className='codicon codicon-ellipsis' aria-hidden='true' />}
                    </button>
                </div>
                {isEditedRow ? <div className='geo-waypoint__edit'>{editFormPanel}</div> : undefined}
            </li>
        );
    };

    return (
        <div className='geo-waypoints'>
            <div className='geo-waypoints__filters' role='group' aria-label='Filtrer les waypoints'>
                <Button
                    variant={filter === 'all' ? 'primary' : 'secondary'}
                    aria-pressed={filter === 'all'}
                    onClick={() => setFilter('all')}
                >
                    {`Tous (${waypoints.length})`}
                </Button>
                {FILTER_ORDER.filter(({ group }) => (counts.get(group) ?? 0) > 0 || filter === group).map(({ group, plural }) => (
                    <Button
                        key={group}
                        variant={filter === group ? 'primary' : 'secondary'}
                        aria-pressed={filter === group}
                        onClick={() => setFilter(filter === group ? 'all' : group)}
                    >
                        {`${plural} (${counts.get(group) ?? 0})`}
                    </Button>
                ))}
                <Button
                    variant='secondary'
                    className='geo-waypoints__map-all'
                    onClick={showAllOnMap}
                    disabled={mappable.length === 0}
                    title={mappable.length === 0 ? 'Aucune position connue dans le filtre courant' : 'Afficher les waypoints du filtre sur la carte'}
                >
                    {`Sur la carte (${mappable.length})`}
                </Button>
                {distanceRef ? <span className='geo-waypoints__ref'>{distanceRef.label}</span> : undefined}
            </div>

            {filtered.length === 0 && !editingFilteredOut ? (
                <div className='geo-waypoints__empty'>
                    Aucun waypoint dans ce filtre.{' '}
                    <button type='button' className='geo-waypoints__clear' onClick={() => setFilter('all')}>Tout afficher</button>
                </div>
            ) : undefined}

            <ul className='geo-waypoints__list'>
                {filtered.map(row)}
                {editingFilteredOut ? waypoints.filter(w => w.id === editingId).map(row) : undefined}
            </ul>
        </div>
    );
};
