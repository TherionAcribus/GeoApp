/**
 * Tableau des géocaches à loguer (ordre d'envoi, type de log, statut, PF…).
 *
 * Extrait de `geocache-log-editor-widget.tsx` (découpage phase 1). Composant pur :
 * tout son état dérive des props, il n'accède jamais au widget parent.
 */

import * as React from '@theia/core/shared/react';
import {
    useReactTable,
    getCoreRowModel,
    getSortedRowModel,
    ColumnDef,
    flexRender,
    SortingState,
} from '@tanstack/react-table';
import { GeocacheIcon } from '../geocache-icon';
import { LogTypeIcon } from '../geocache-log-type-icons';
import { DnfBadge } from './dnf-badge';
import {
    alreadyFoundTooltip,
    describeGpsVisitHint,
    getLogTypeLabel,
    isJustLogged,
    isPendingDnf,
    isPreviouslyFound,
    sanitizeLogTypeForGeocache,
} from './helpers';
import { SubmitBadge } from './submit-badge';
import { GeocacheListItem, GpsVisitHint, LogTypeValue, SubmissionStatus } from './types';
import { favoritePercent, favoritePercentHint, formatFavoritePercent } from '../favorite-percent';
import { OutingPlanCacheFlags, badgesForFlags, formatOutingMinutes } from '../outing-plan-types';
// Les badges de sortie sont habillés par la feuille du panneau « Sortie ».
import '../../../src/browser/style/outing-plan.css';

/**
 * Badges d'analyse d'une cache, ou rien.
 *
 * L'infobulle nomme la sortie d'origine : ces signaux viennent d'un modèle et d'une date,
 * pas d'un calcul de GeoApp, et le log-editor est justement l'endroit où l'on regarde la
 * liste du jour longtemps après l'avoir analysée.
 */
function outingBadges(entry: OutingPlanCacheFlags | undefined): React.ReactNode {
    const badges = badgesForFlags(entry?.flags);
    if (!entry || badges.length === 0) {
        return undefined;
    }
    const duration = formatOutingMinutes(entry.minutes);
    const gear = entry.gear.length > 0 ? ` — ${entry.gear.join(', ')}` : '';
    return (
        <span
            className='geoapp-outing-badges-cell'
            title={`${badges.map(badge => badge.label).join(' · ')}${gear}`
                + `${duration ? ` — ${duration}` : ''}
Analyse du ${entry.outing_date}`}
        >
            {badges.map(badge => (
                <span key={badge.label} className={`geoapp-outing-badge severity-${badge.severity}`}>
                    {badge.short}
                </span>
            ))}
        </span>
    );
}

function gpsVisitBadge(hint: GpsVisitHint | undefined): React.ReactNode {
    if (!hint) {
        return undefined;
    }
    return (
        <span className='geoapp-log-table__gps' title={describeGpsVisitHint(hint)}>
            📟 {hint.time}{hint.hasNm ? ' ⚠️' : ''}{hint.comment ? ' 💬' : ''}
        </span>
    );
}

const GeocacheLogEditorGeocachesTableImpl: React.FC<{
    data: GeocacheListItem[];
    logType: LogTypeValue;
    perCacheLogType: Record<number, LogTypeValue>;
    perCacheFavorite: Record<number, boolean>;
    perCacheSubmitStatus: Record<number, SubmissionStatus>;
    perCacheSubmitReference: Record<number, string | undefined>;
    /** Raison du dernier échec, par géocache : sert d'infobulle sur le badge d'échec. */
    perCacheSubmitError: Record<number, string | undefined>;
    onToggleFavorite: (geocacheId: number, nextValue: boolean) => void;
    onToggleLogType: (geocacheId: number, nextValue: LogTypeValue) => void;
    /** « Pas parti, renvoyer » sur un log au résultat incertain, après vérification sur la page de la cache. */
    onRetryUncertain?: (geocacheId: number) => void;
    /** Ordre d'envoi manuel : la liste complète des identifiants, dans le nouvel ordre. */
    onReorder: (orderedGeocacheIds: number[]) => void;
    reorderDisabled?: boolean;
    remainingFavoritePoints: number;
    /**
     * Vrai tant que le stock de PF n'est pas connu (synchronisation avec Geocaching.com
     * en cours) : les cases restent grisées, mais l'infobulle ne prétend pas que le
     * stock est épuisé.
     */
    favoritePointsPending?: boolean;
    /**
     * Signaux de la dernière analyse IA de sortie, par code GC.
     *
     * Rendus dans la cellule du code plutôt que dans une colonne à eux : ce tableau a un
     * jeu de colonnes fixe et déjà dense, et un badge collé au code se lit de toute façon
     * mieux qu'une colonne de plus à mettre en regard.
     */
    outingFlags?: Record<string, OutingPlanCacheFlags>;
    /** Ce que le GPS a noté, par géocache (onglet ouvert depuis les visites GPS). */
    gpsVisits?: Record<number, GpsVisitHint>;
    maxHeight?: number;
}> = ({ data, logType, perCacheLogType, perCacheFavorite, perCacheSubmitStatus, perCacheSubmitReference, perCacheSubmitError, onToggleFavorite, onToggleLogType, onRetryUncertain, onReorder, reorderDisabled = false, remainingFavoritePoints, favoritePointsPending = false, outingFlags, gpsVisits, maxHeight = 220 }) => {
    const [sorting, setSorting] = React.useState<SortingState>([]);
    const [draggedId, setDraggedId] = React.useState<number | null>(null);
    const [dropIndicator, setDropIndicator] = React.useState<{ id: number; position: 'before' | 'after' } | null>(null);

    const canReorder = !reorderDisabled && data.length > 1;

    const rowRefs = React.useRef<Record<number, HTMLTableRowElement | null>>({});
    /** Ordre actuellement affiché (donc éventuellement trié) : c'est lui que le glisser-déposer manipule. */
    const displayedIdsRef = React.useRef<number[]>([]);

    /** Un déplacement fige l'ordre affiché comme ordre d'envoi : le tri éventuel est abandonné. */
    const commitOrder = (orderedIds: number[]): void => {
        setSorting([]);
        setDraggedId(null);
        setDropIndicator(null);
        onReorder(orderedIds);
    };

    const moveRelativeTo = (sourceId: number, targetId: number, position: 'before' | 'after'): void => {
        if (sourceId === targetId) {
            setDropIndicator(null);
            setDraggedId(null);
            return;
        }
        const order = displayedIdsRef.current.filter(id => id !== sourceId);
        const targetIndex = order.indexOf(targetId);
        if (targetIndex === -1) {
            setDropIndicator(null);
            setDraggedId(null);
            return;
        }
        order.splice(position === 'after' ? targetIndex + 1 : targetIndex, 0, sourceId);
        commitOrder(order);
    };

    const moveByOffset = (geocacheId: number, delta: number): void => {
        const order = [...displayedIdsRef.current];
        const from = order.indexOf(geocacheId);
        const to = from + delta;
        if (from === -1 || to < 0 || to >= order.length) {
            return;
        }
        order.splice(from, 1);
        order.splice(to, 0, geocacheId);
        commitOrder(order);
    };

    const columns = React.useMemo<ColumnDef<GeocacheListItem>[]>(() => {
        const getPlacedTs = (iso: string | null | undefined): number | undefined => {
            if (!iso) {
                return undefined;
            }
            const ts = Date.parse(iso);
            return isFinite(ts) ? ts : undefined;
        };

        const formatPlaced = (iso: string | null | undefined): string => {
            if (!iso) {
                return '—';
            }
            const ts = Date.parse(iso);
            if (!isFinite(ts)) {
                return '—';
            }
            return new Date(ts).toISOString().slice(0, 10);
        };

        const statusBadge = (gc: GeocacheListItem): React.ReactNode => (
            <SubmitBadge
                status={perCacheSubmitStatus[gc.id]}
                reference={perCacheSubmitReference[gc.id]}
                error={perCacheSubmitError[gc.id]}
                compact
                isSkipped={sanitizeLogTypeForGeocache(perCacheLogType[gc.id] ?? logType, gc) === 'skip'}
            />
        );

        return [
            {
                id: 'order',
                header: () => <span title="Ordre d'envoi des logs">#</span>,
                cell: ({ row }) => {
                    const gc = row.original;
                    return (
                        <div className='geoapp-log-table__order'>
                            <span className='geoapp-log-table__order-index'>
                                {row.index + 1}
                            </span>
                            <span
                                draggable={canReorder}
                                onDragStart={e => {
                                    if (!canReorder) {
                                        e.preventDefault();
                                        return;
                                    }
                                    if (e.dataTransfer) {
                                        e.dataTransfer.effectAllowed = 'move';
                                        try {
                                            e.dataTransfer.setData('text/plain', String(gc.id));
                                        } catch {
                                            // certains navigateurs refusent setData hors dragstart utilisateur
                                        }
                                        const rowEl = rowRefs.current[gc.id];
                                        if (rowEl) {
                                            try {
                                                e.dataTransfer.setDragImage(rowEl, 16, 12);
                                            } catch {
                                                // image de drag par défaut
                                            }
                                        }
                                    }
                                    setDraggedId(gc.id);
                                }}
                                onDragEnd={() => {
                                    setDraggedId(null);
                                    setDropIndicator(null);
                                }}
                                onKeyDown={e => {
                                    if (!canReorder || !e.altKey) {
                                        return;
                                    }
                                    if (e.key === 'ArrowUp') {
                                        e.preventDefault();
                                        moveByOffset(gc.id, -1);
                                    } else if (e.key === 'ArrowDown') {
                                        e.preventDefault();
                                        moveByOffset(gc.id, 1);
                                    }
                                }}
                                role='button'
                                tabIndex={canReorder ? 0 : -1}
                                aria-label={`Déplacer ${gc.gc_code} dans l'ordre d'envoi`}
                                title={canReorder
                                    ? "Glisser pour changer l'ordre d'envoi (Alt + ↑/↓ au clavier)"
                                    : "Réordonnancement indisponible"}
                                className={canReorder
                                    ? 'geoapp-log-table__grip'
                                    : 'geoapp-log-table__grip geoapp-log-table__grip--disabled'}
                            >
                                ⠿
                            </span>
                        </div>
                    );
                },
                enableSorting: false,
            },
            {
                id: 'status',
                header: 'Statut',
                cell: ({ row }) => (
                    <div className='geoapp-log-table__status'>
                        {statusBadge(row.original)}
                        {perCacheSubmitStatus[row.original.id] === 'uncertain' && onRetryUncertain && (
                            <button
                                className='theia-button secondary geoapp-log-table__retry-uncertain'
                                title="À utiliser seulement après avoir vérifié sur la page de la cache que le log n'existe pas"
                                onClick={() => onRetryUncertain(row.original.id)}
                            >
                                Pas parti, renvoyer
                            </button>
                        )}
                    </div>
                ),
                sortingFn: (a, b) => {
                    const rank = (s: SubmissionStatus | undefined): number => {
                        if (s === 'failed') {
                            return 0;
                        }
                        if (s === 'uncertain') {
                            return 1;
                        }
                        if (s === 'skipped') {
                            return 2;
                        }
                        if (s === 'ok') {
                            return 3;
                        }
                        return 4;
                    };
                    return rank(perCacheSubmitStatus[a.original.id]) - rank(perCacheSubmitStatus[b.original.id]);
                },
            },
            {
                accessorKey: 'gc_code',
                header: 'GC',
                cell: ({ row }) => (
                    <div className='geoapp-log-table__code'>
                        <strong>{row.original.gc_code}</strong>
                        {isPreviouslyFound(row.original, perCacheSubmitStatus) && (
                            <LogTypeIcon kind='found' size={15} title={alreadyFoundTooltip(row.original)} />
                        )}
                        {isPendingDnf(
                            row.original,
                            sanitizeLogTypeForGeocache(perCacheLogType[row.original.id] ?? logType, row.original),
                            perCacheSubmitStatus
                        ) && <DnfBadge compact />}
                        {outingBadges(outingFlags?.[row.original.gc_code])}
                        {gpsVisitBadge(gpsVisits?.[row.original.id])}
                    </div>
                ),
            },
            {
                id: 'log_type',
                header: 'Log',
                cell: ({ row }) => {
                    const gc = row.original;
                    const justLogged = isJustLogged(gc, perCacheSubmitStatus);
                    const previouslyFound = isPreviouslyFound(gc, perCacheSubmitStatus);
                    const current = sanitizeLogTypeForGeocache(perCacheLogType[gc.id] ?? logType, gc);
                    return (
                        <select
                            className={isPendingDnf(gc, current, perCacheSubmitStatus)
                                ? 'theia-select geoapp-log-select geoapp-log-select--dnf'
                                : 'theia-select geoapp-log-select'}
                            value={current}
                            onChange={e => onToggleLogType(gc.id, e.target.value as LogTypeValue)}
                            disabled={justLogged}
                            title={justLogged
                                ? 'Log déjà envoyé pour cette géocache'
                                : previouslyFound ? alreadyFoundTooltip(gc) : undefined}
                        >
                            <option value='found' disabled={previouslyFound}>{getLogTypeLabel('found')}</option>
                            <option value='dnf'>{getLogTypeLabel('dnf')}</option>
                            <option value='note'>{getLogTypeLabel('note')}</option>
                            <option value='skip'>{getLogTypeLabel('skip')}</option>
                        </select>
                    );
                },
                enableSorting: false,
            },
            {
                accessorKey: 'name',
                header: 'Nom',
                cell: info => (
                    <div className='geoapp-log-table__name' title={info.getValue() as string}>
                        {info.getValue() as string}
                    </div>
                ),
            },
            {
                accessorKey: 'owner',
                header: 'Owner',
                cell: info => {
                    const owner = (info.getValue() as string | undefined) || '';
                    if (!owner) {
                        return <span className='geoapp-log-table__cell--empty'>—</span>;
                    }
                    return (
                        <div
                            className='geoapp-log-table__owner'
                            title={owner}
                        >
                            {owner}
                        </div>
                    );
                },
                sortingFn: 'alphanumeric',
            },
            {
                accessorKey: 'cache_type',
                header: 'Type',
                cell: info => {
                    const type = (info.getValue() as string | undefined) || '';
                    if (!type) {
                        return <span className='geoapp-log-table__cell--empty'>—</span>;
                    }
                    return (
                        <div className='geoapp-log-table__type'>
                            <GeocacheIcon type={type} size={18} showLabel={false} />
                            <span className='geoapp-log-table__cell--muted'>{type}</span>
                        </div>
                    );
                },
                sortingFn: 'alphanumeric',
            },
            {
                id: 'placed_at',
                header: 'Posée',
                accessorFn: row => getPlacedTs(row.placed_at),
                cell: ({ row }) => <span className='geoapp-log-table__cell--muted'>{formatPlaced(row.original.placed_at)}</span>,
            },
            {
                accessorKey: 'favorites_count',
                header: 'PF',
                cell: info => <span className='geoapp-log-table__cell'>{typeof info.getValue() === 'number' ? (info.getValue() as number) : '—'}</span>,
            },
            {
                id: 'pf_pct',
                header: '%PF',
                accessorFn: row => favoritePercent(row).value,
                cell: ({ row }) => (
                    <span className='geoapp-log-table__cell--muted' title={favoritePercentHint(row.original)}>
                        {formatFavoritePercent(row.original)}
                    </span>
                ),
            },
            {
                id: 'fav',
                header: 'Donner PF',
                cell: ({ row }) => {
                    const gc = row.original;
                    const currentLogType = sanitizeLogTypeForGeocache(perCacheLogType[gc.id] ?? logType, gc);
                    const isChecked = perCacheFavorite[gc.id] === true;
                    const noPointsLeft = !isChecked && remainingFavoritePoints <= 0;
                    const disabled = currentLogType !== 'found' || perCacheSubmitStatus[gc.id] === 'ok' || noPointsLeft;
                    return (
                        <input
                            type='checkbox'
                            checked={isChecked}
                            onChange={e => onToggleFavorite(gc.id, e.target.checked)}
                            disabled={disabled}
                            title={noPointsLeft
                                ? (favoritePointsPending
                                    ? 'Synchronisation du stock de PF avec Geocaching.com…'
                                    : 'Plus de PF disponibles')
                                : ''}
                        />
                    );
                },
                enableSorting: false,
            },
        ];
    }, [data, canReorder, logType, perCacheLogType, perCacheFavorite, perCacheSubmitStatus, perCacheSubmitReference, perCacheSubmitError, onToggleFavorite, onToggleLogType, onRetryUncertain, remainingFavoritePoints, favoritePointsPending, outingFlags, gpsVisits]);

    const table = useReactTable({
        data,
        columns,
        state: { sorting },
        onSortingChange: setSorting,
        getCoreRowModel: getCoreRowModel(),
        getSortedRowModel: getSortedRowModel(),
    });

    const displayedRows = table.getRowModel().rows;
    displayedIdsRef.current = displayedRows.map(row => row.original.id);

    // L'ordre affiché est l'ordre d'envoi : un tri par colonne est donc reporté sur la liste
    // du parent, pour que les blocs de texte par cache et l'envoi suivent ce que l'on voit.
    const displayedIdsKey = displayedIdsRef.current.join(',');
    const dataIdsKey = data.map(gc => gc.id).join(',');
    React.useEffect(() => {
        if (displayedIdsKey !== dataIdsKey) {
            onReorder([...displayedIdsRef.current]);
        }
        // `onReorder` est recréé à chaque rendu du parent : le comparer relancerait l'effet pour rien.
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [displayedIdsKey, dataIdsKey]);

    const alreadyFoundCount = data.filter(gc => isPreviouslyFound(gc, perCacheSubmitStatus)).length;
    const justLoggedCount = data.filter(gc => isJustLogged(gc, perCacheSubmitStatus)).length;
    const dnfCount = data.filter(gc => isPendingDnf(
        gc,
        sanitizeLogTypeForGeocache(perCacheLogType[gc.id] ?? logType, gc),
        perCacheSubmitStatus
    )).length;

    return (
        <div className='geoapp-log-table'>
            <div className='geoapp-log-table__caption'>
                <span>Géocaches</span>
                {alreadyFoundCount > 0 && (
                    <span
                        className='geoapp-log-pill geoapp-log-pill--found'
                        title={'Une géocache ne peut être loguée "Found it" qu\'une seule fois : ces lignes sont passées en "Ne pas loguer".'}
                    >
                        <LogTypeIcon kind='found' size={13} />
                        {alreadyFoundCount} déjà trouvée{alreadyFoundCount > 1 ? 's' : ''} — "Found it" indisponible
                    </span>
                )}
                {justLoggedCount > 0 && (
                    <span
                        className='geoapp-log-pill geoapp-log-pill--logged'
                        title='Logs envoyés sur Geocaching.com pendant cette session : ces géocaches ne peuvent plus être reloguées ici.'
                    >
                        ✅ {justLoggedCount} loguée{justLoggedCount > 1 ? 's' : ''}
                    </span>
                )}
                {dnfCount > 0 && (
                    <span
                        className='geoapp-log-pill geoapp-log-pill--dnf'
                        title={'Ces géocaches partiront en "Didn\'t find it".'}
                    >
                        <LogTypeIcon kind='dnf' size={13} />
                        {dnfCount} DNF
                    </span>
                )}
                {canReorder && (
                    <span
                        className='geoapp-log-table__hint'
                        title="L'ordre du tableau est l'ordre d'envoi des logs, celui des blocs de texte par cache et celui de la numérotation @cache_count."
                    >
                        Glisser ⠿ (ou trier une colonne) pour changer l'ordre d'envoi
                    </span>
                )}
            </div>
            {/* La hauteur maximale est une prop du composant, d'où le style en ligne. */}
            <div className='geoapp-log-table__scroll' style={{ maxHeight }}>
                <table className='geoapp-log-table__grid'>
                    <thead>
                        {table.getHeaderGroups().map(headerGroup => (
                            <tr key={headerGroup.id}>
                                {headerGroup.headers.map(header => (
                                    <th
                                        key={header.id}
                                        className={header.column.getCanSort() ? 'geoapp-log-table__th--sortable' : undefined}
                                        onClick={header.column.getToggleSortingHandler()}
                                    >
                                        {flexRender(header.column.columnDef.header, header.getContext())}
                                        {header.column.getIsSorted() === 'asc' && <span className='geoapp-log-table__sort'>▲</span>}
                                        {header.column.getIsSorted() === 'desc' && <span className='geoapp-log-table__sort'>▼</span>}
                                    </th>
                                ))}
                            </tr>
                        ))}
                    </thead>
                    <tbody>
                        {displayedRows.map(row => {
                            const gc = row.original;
                            const isDragged = draggedId === gc.id;
                            const indicator = dropIndicator?.id === gc.id ? dropIndicator.position : undefined;
                            const currentLogType = sanitizeLogTypeForGeocache(perCacheLogType[gc.id] ?? logType, gc);
                            // Le DNF choisi passe devant l'info "déjà trouvée" : c'est ce qui va réellement être envoyé.
                            const stateModifier = isJustLogged(gc, perCacheSubmitStatus)
                                ? 'geoapp-log-table__row--logged'
                                : isPendingDnf(gc, currentLogType, perCacheSubmitStatus)
                                    ? 'geoapp-log-table__row--dnf'
                                    : isPreviouslyFound(gc, perCacheSubmitStatus)
                                        ? 'geoapp-log-table__row--found'
                                        : '';
                            // "Ne pas loguer" : la ligne reste lisible mais se démarque de celles qui partiront.
                            const isSkipped = currentLogType === 'skip'
                                && !isJustLogged(gc, perCacheSubmitStatus);
                            const rowClassName = [
                                stateModifier,
                                isDragged ? 'geoapp-log-table__row--dragged' : '',
                                !isDragged && isSkipped ? 'geoapp-log-table__row--skipped' : '',
                                indicator === 'before' ? 'geoapp-log-table__row--drop-before' : '',
                                indicator === 'after' ? 'geoapp-log-table__row--drop-after' : '',
                            ].filter(Boolean).join(' ');
                            return (
                                <tr
                                    key={row.id}
                                    ref={el => { rowRefs.current[gc.id] = el; }}
                                    onDragOver={e => {
                                        if (draggedId === null) {
                                            return;
                                        }
                                        e.preventDefault();
                                        if (e.dataTransfer) {
                                            e.dataTransfer.dropEffect = 'move';
                                        }
                                        const rect = e.currentTarget.getBoundingClientRect();
                                        const position = e.clientY - rect.top < rect.height / 2 ? 'before' : 'after';
                                        if (dropIndicator?.id !== gc.id || dropIndicator.position !== position) {
                                            setDropIndicator({ id: gc.id, position });
                                        }
                                    }}
                                    onDrop={e => {
                                        if (draggedId === null) {
                                            return;
                                        }
                                        e.preventDefault();
                                        const rect = e.currentTarget.getBoundingClientRect();
                                        const position = e.clientY - rect.top < rect.height / 2 ? 'before' : 'after';
                                        moveRelativeTo(draggedId, gc.id, position);
                                    }}
                                    className={rowClassName || undefined}
                                    title={isJustLogged(gc, perCacheSubmitStatus)
                                        ? 'Log envoyé — cette géocache ne peut plus être loguée ici'
                                        : isPreviouslyFound(gc, perCacheSubmitStatus)
                                            ? alreadyFoundTooltip(gc)
                                            : isSkipped
                                                ? 'Ne pas loguer : cette géocache sera ignorée à l\'envoi'
                                                : undefined}
                                >
                                    {row.getVisibleCells().map(cell => (
                                        <td key={cell.id}>
                                            {flexRender(cell.column.columnDef.cell, cell.getContext())}
                                        </td>
                                    ))}
                                </tr>
                            );
                        })}
                    </tbody>
                </table>
            </div>
        </div>
    );
};

/**
 * Le tableau n'a aucune raison d'être redessiné à chaque frappe dans une zone de texte :
 * toutes ses props sont des valeurs simples ou des références stables (les Record sont
 * remplacés, jamais mutés), la comparaison superficielle de `React.memo` suffit donc.
 */
export const GeocacheLogEditorGeocachesTable = React.memo(GeocacheLogEditorGeocachesTableImpl);
