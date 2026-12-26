import * as React from 'react';
import { GC_PERSONAL_NOTE_MAX_CHARS, GeocacheNoteDto, GeocacheNoteHistoryItem, GeocacheNoteType, GlobalNoteDto, HypothesisType } from './geocache-notes-types';
import {
    CATEGORIES,
    Category,
    USER_CREATABLE_TYPES,
    isHypothesisType,
    categoryOf,
    noteKind,
    statusLabel,
    noteMatchesQuery
} from './resolution-notes';
import { NotesMarkdownEditor, NoteImageSupport } from './geocache-notes-markdown-editor';
import { CoordinateClickHandler, renderLogMarkdown } from './log-markdown-renderer';
import { NoteCoordinate } from './note-coordinates';
import { CoordinateMenu } from './note-coordinate-menu';
import { GlobalNotesView } from './geocache-global-notes-view';
import { EmptyState, LoadingState } from './state-views';
import '../../src/browser/style/resolution-notes.css';

export interface GeocacheNotesViewProps {
    geocacheId?: number;
    geocacheCode?: string;
    geocacheName?: string;
    /** Images dans les notes du carnet (galerie + upload + collage). Absent de
     * l'éditeur de la note GC.com, vouée à partir vers un service sans images. */
    imageSupport?: NoteImageSupport;
    notes: GeocacheNoteDto[];
    gcPersonalNote: string | null;
    gcPersonalNoteSyncedAt: string | null;
    gcPersonalNoteLastPushedAt: string | null;
    isLoading: boolean;
    isCreating: boolean;
    isSyncingFromGc: boolean;
    syncingNoteId?: number;
    isSavingEdit: boolean;
    hypothesisPendingNoteId?: number;
    newNoteContent: string;
    newNoteType: GeocacheNoteType;
    editingNoteId?: number;
    editingContent: string;
    editingType: GeocacheNoteType;
    isEditingGcNote: boolean;
    editingGcNoteContent: string;
    isSavingGcNote: boolean;
    onSyncFromGeocaching: () => void;
    onExportNotes: () => void;
    onExportAllNotes: () => void;
    onImportNotes: () => void;
    onNewNoteContentChange: (value: string) => void;
    onNewNoteTypeChange: (value: GeocacheNoteType) => void;
    onCreateNote: () => void;
    onStartEdit: (note: GeocacheNoteDto) => void;
    onDeleteNote: (note: GeocacheNoteDto) => void;
    onTogglePinNote: (note: GeocacheNoteDto) => void;
    onSyncNoteToGeocaching: (note: GeocacheNoteDto) => void;
    onEditingContentChange: (value: string) => void;
    onEditingTypeChange: (value: GeocacheNoteType) => void;
    onCancelEdit: () => void;
    onSaveEdit: () => void;
    onStartEditGcNote: () => void;
    onCancelEditGcNote: () => void;
    onEditingGcNoteContentChange: (value: string) => void;
    onSaveGcNote: () => void;
    onHypothesisStatus: (note: GeocacheNoteDto, next: HypothesisType) => void;
    historyItems: GeocacheNoteHistoryItem[];
    historyExpanded: boolean;
    isLoadingHistory: boolean;
    restoringHistoryId?: number;
    onToggleHistory: () => void;
    onRestoreHistoryItem: (item: GeocacheNoteHistoryItem) => void;
    onCreateWaypointAtCoordinate: (coordinate: NoteCoordinate) => void;
    onSetCorrectedCoordinates: (coordinate: NoteCoordinate) => void;
    activeTab: 'current' | 'global';
    onTabChange: (tab: 'current' | 'global') => void;
    globalNotes: GlobalNoteDto[];
    isLoadingGlobal: boolean;
    onOpenGeocache: (geocacheId: number, name: string) => void;
    onGlobalCreateWaypoint: (geocacheId: number, coordinate: NoteCoordinate) => void;
    onGlobalSetCorrected: (geocacheId: number, coordinate: NoteCoordinate) => void;
    onRefreshGlobal: () => void;
}

// Formatting via Intl (toLocaleString) is relatively costly and timestamps are stable
// strings that recur across renders/notes, so we memoize on the raw value.
const dateTimeCache = new Map<string, string>();

function formatDateTime(value: string | null | undefined): string | undefined {
    if (!value) {
        return undefined;
    }
    const cached = dateTimeCache.get(value);
    if (cached !== undefined) {
        return cached;
    }
    const formatted = new Date(value).toLocaleString('fr-FR');
    dateTimeCache.set(value, formatted);
    return formatted;
}

// Date relative ("il y a 2 h", "il y a 3 j") avec fallback sur la date absolue
// au-dela de 7 jours. Non memoisee : le resultat depend de l'heure courante.
function formatRelativeDateTime(value: string | null | undefined): string | undefined {
    if (!value) {
        return undefined;
    }
    const date = new Date(value);
    const now = new Date();
    const diffMs = now.getTime() - date.getTime();
    const diffMin = Math.floor(diffMs / 60000);
    const diffH = Math.floor(diffMin / 60);
    const diffD = Math.floor(diffH / 24);

    if (diffMin < 1) {
        return 'à l\'instant';
    }
    if (diffMin < 60) {
        return `il y a ${diffMin} min`;
    }
    if (diffH < 24) {
        return `il y a ${diffH} h`;
    }
    if (diffD < 7) {
        return `il y a ${diffD} j`;
    }
    // Au-dela de 7 jours, on retombe sur la date absolue (memoisee).
    return formatDateTime(value);
}

function getPersonalNoteTimestamp(
    gcPersonalNoteSyncedAt: string | null,
    gcPersonalNoteLastPushedAt: string | null
): string {
    const parts: string[] = [];
    const importedAt = formatDateTime(gcPersonalNoteSyncedAt);
    const pushedAt = formatDateTime(gcPersonalNoteLastPushedAt);

    if (importedAt) {
        parts.push(`Importee le ${importedAt}`);
    }
    if (pushedAt) {
        parts.push(`Envoyee le ${pushedAt}`);
    }

    return parts.join(' - ');
}

function renderEmptyState(): React.JSX.Element {
    return <EmptyState fullHeight icon='fa-sticky-note' title='Sélectionnez une géocache pour voir ses notes' />;
}

/** Selecteur de type/categorie pour la saisie et l'edition. */
function TypeSelect(props: {
    id: string;
    label: string;
    value: GeocacheNoteType;
    onChange: (value: GeocacheNoteType) => void;
    disabled?: boolean;
}): React.JSX.Element {
    // Une hypothese quel que soit son statut s'affiche 'Hypothèse' : le statut
    // est preserve au save par le widget, jamais reinitialise par ce selecteur.
    const selectValue = isHypothesisType(props.value) ? 'hypothesis' : props.value;
    return (
        <label className='geo-carnet__field' htmlFor={props.id}>
            <span className='geo-carnet__field-label'>{props.label}</span>
            <select
                id={props.id}
                className='geo-carnet__select'
                value={selectValue}
                disabled={props.disabled}
                onChange={e => props.onChange(e.target.value as GeocacheNoteType)}
            >
                {USER_CREATABLE_TYPES.map(t => (
                    <option key={t} value={t}>{noteKind({ note_type: t }).label}</option>
                ))}
                {props.value === 'system' ? <option value='system'>Système</option> : undefined}
            </select>
        </label>
    );
}

interface NoteItemProps {
    note: GeocacheNoteDto;
    isEditing: boolean;
    isSyncing: boolean;
    isHypothesisPending: boolean;
    /** Un statut d'hypothèse est en vol (sur n'importe quelle note). */
    statusBusy: boolean;
    /** Une édition est déjà ouverte : pas de seconde édition parallèle. */
    editLocked: boolean;
    isSavingEdit: boolean;
    editingContent: string;
    editingType: GeocacheNoteType;
    onStartEdit: (note: GeocacheNoteDto) => void;
    onDeleteNote: (note: GeocacheNoteDto) => void;
    onTogglePinNote: (note: GeocacheNoteDto) => void;
    onSyncNoteToGeocaching: (note: GeocacheNoteDto) => void;
    onEditingContentChange: (value: string) => void;
    onEditingTypeChange: (value: GeocacheNoteType) => void;
    onCancelEdit: () => void;
    onSaveEdit: () => void;
    onHypothesisStatus: (note: GeocacheNoteDto, next: HypothesisType) => void;
    onCoordinateClick: CoordinateClickHandler;
    imageSupport?: NoteImageSupport;
}

const NoteItem = React.memo(function NoteItem(props: NoteItemProps): React.JSX.Element {
    const { note, isEditing, isSyncing, isHypothesisPending, statusBusy, editLocked } = props;
    const isUserNote = note.source === 'user';
    const isHypothesis = isHypothesisType(note.note_type);
    const pending = isSyncing || isHypothesisPending;
    const kind = noteKind(note);
    const createdRelative = formatRelativeDateTime(note.created_at);
    const createdAbsolute = formatDateTime(note.created_at);
    const updatedRelative = formatRelativeDateTime(note.updated_at);
    const isModified = note.updated_at && note.updated_at !== note.created_at;

    // Retour visuel de la copie : l'icône passe en coche un instant.
    const [copied, setCopied] = React.useState(false);
    const copyTimerRef = React.useRef<number | undefined>(undefined);
    React.useEffect(() => () => window.clearTimeout(copyTimerRef.current), []);

    const handleCopy = (): void => {
        if (note.content) {
            void navigator.clipboard.writeText(note.content).then(() => {
                setCopied(true);
                window.clearTimeout(copyTimerRef.current);
                copyTimerRef.current = window.setTimeout(() => setCopied(false), 1500);
            });
        }
    };

    return (
        <div className={`geo-carnet__item${note.pinned ? ' geo-carnet__item--pinned' : ''}`} data-note-id={note.id} data-busy={pending || undefined}>
            <div className='geo-carnet__item-head'>
                <span className={`geo-carnet__badge geo-carnet__badge--${categoryOf(note)}`}>
                    <span className={`codicon ${kind.icon}`} aria-hidden='true' />
                    {kind.label}
                </span>
                {isHypothesis ? (
                    <span className={`geo-carnet__status geo-carnet__status--${note.note_type}`}>
                        <span className={`codicon ${note.note_type === 'hypothesis_validated' ? 'codicon-pass' : note.note_type === 'hypothesis_rejected' ? 'codicon-error' : 'codicon-question'}`} aria-hidden='true' />
                        {statusLabel(note.note_type)}
                    </span>
                ) : undefined}
                {createdRelative ? (
                    <span className='geo-carnet__meta' title={createdAbsolute}>
                        {createdRelative}
                        {isModified && updatedRelative ? ` · modifiée ${updatedRelative}` : ''}
                    </span>
                ) : undefined}
                <span className='geo-carnet__spacer' />
                <div className='geo-carnet__actions'>
                    <button
                        onClick={() => props.onTogglePinNote(note)}
                        disabled={isEditing}
                        className={`geo-carnet__action${note.pinned ? ' geo-carnet__action--pinned' : ''}`}
                        title={note.pinned ? 'Désépingler la note' : 'Épingler la note en tête du carnet'}
                        aria-label={note.pinned ? 'Désépingler la note' : 'Épingler la note'}
                        aria-pressed={note.pinned ? true : undefined}
                    >
                        <span className={`codicon ${note.pinned ? 'codicon-pinned' : 'codicon-pin'}`} aria-hidden='true' />
                    </button>
                    <button
                        onClick={handleCopy}
                        className='geo-carnet__action'
                        title={copied ? 'Copié !' : 'Copier le contenu de la note'}
                        aria-label={copied ? 'Contenu copié' : 'Copier le contenu de la note'}
                    >
                        <span className={`codicon ${copied ? 'codicon-check geo-carnet__copied' : 'codicon-copy'}`} aria-hidden='true' />
                    </button>
                    {isUserNote ? (
                        <button
                            onClick={() => props.onSyncNoteToGeocaching(note)}
                            disabled={pending || isEditing}
                            className='geo-carnet__action'
                            title='Envoyer cette note vers Geocaching.com'
                            aria-label='Envoyer cette note vers Geocaching.com'
                        >
                            <span className={`codicon ${isSyncing ? 'codicon-loading codicon-modifier-spin' : 'codicon-cloud-upload'}`} aria-hidden='true' />
                        </button>
                    ) : undefined}
                    {isUserNote && !isHypothesisPending && !editLocked ? (
                        <button
                            onClick={() => props.onStartEdit(note)}
                            className='geo-carnet__action'
                            title='Modifier la note'
                            aria-label='Modifier la note'
                        >
                            <span className='codicon codicon-edit' aria-hidden='true' />
                        </button>
                    ) : undefined}
                    <button
                        onClick={() => props.onDeleteNote(note)}
                        disabled={isHypothesisPending || isEditing}
                        className='geo-carnet__action'
                        title='Supprimer la note'
                        aria-label='Supprimer la note'
                    >
                        <span className='codicon codicon-trash' aria-hidden='true' />
                    </button>
                </div>
            </div>
            {isEditing ? (
                <NotesMarkdownEditor
                    imageSupport={props.imageSupport}
                    value={props.editingContent}
                    onChange={props.onEditingContentChange}
                    onKeyDown={event => {
                        if (event.key === 'Escape') {
                            if (props.isSavingEdit) { return; }
                            event.preventDefault();
                            props.onCancelEdit();
                        } else if ((event.ctrlKey || event.metaKey) && event.key === 'Enter'
                            && props.editingContent.trim().length > 0 && !props.isSavingEdit) {
                            event.preventDefault();
                            props.onSaveEdit();
                        }
                    }}
                    autoFocus={true}
                    rows={3}
                    disabled={props.isSavingEdit}
                    previewKeyPrefix={`note-edit-${note.id}`}
                    footer={
                        <div className='geo-carnet__edit-footer'>
                            <TypeSelect
                                id={`note-type-edit-${note.id}`}
                                label='Type'
                                value={props.editingType}
                                onChange={props.onEditingTypeChange}
                                disabled={props.isSavingEdit}
                            />
                            <div className='geo-carnet__edit-buttons'>
                                <button
                                    onClick={props.onCancelEdit}
                                    className='geo-carnet__action geo-carnet__action--labelled'
                                    disabled={props.isSavingEdit}
                                >
                                    Annuler
                                </button>
                                <button
                                    onClick={props.onSaveEdit}
                                    disabled={props.isSavingEdit || props.editingContent.trim().length === 0}
                                    className='geo-carnet__action geo-carnet__action--primary'
                                >
                                    {props.isSavingEdit ? 'Enregistrement…' : 'Sauvegarder'}
                                </button>
                            </div>
                        </div>
                    }
                />
            ) : (
                <div className='geo-carnet__content'>
                    {renderLogMarkdown(note.content || '', `note-${note.id}`, { onCoordinateClick: props.onCoordinateClick })}
                </div>
            )}
            {isUserNote && isHypothesis && !isEditing ? (
                <div className='geo-carnet__hyp-actions'>
                    {note.note_type === 'hypothesis' ? (
                        <>
                            <button
                                className='geo-carnet__action geo-carnet__action--labelled'
                                disabled={statusBusy}
                                title="Marquer l'hypothèse comme validée"
                                onClick={() => props.onHypothesisStatus(note, 'hypothesis_validated')}
                            >
                                <span className='codicon codicon-pass' aria-hidden='true' /> Valider
                            </button>
                            <button
                                className='geo-carnet__action geo-carnet__action--labelled'
                                disabled={statusBusy}
                                title="Écarter l'hypothèse"
                                onClick={() => props.onHypothesisStatus(note, 'hypothesis_rejected')}
                            >
                                <span className='codicon codicon-error' aria-hidden='true' /> Écarter
                            </button>
                        </>
                    ) : (
                        <button
                            className='geo-carnet__action geo-carnet__action--labelled'
                            disabled={statusBusy}
                            title="Rouvrir l'hypothèse (en cours)"
                            onClick={() => props.onHypothesisStatus(note, 'hypothesis')}
                        >
                            <span className='codicon codicon-debug-restart' aria-hidden='true' /> Rouvrir
                        </button>
                    )}
                    {isHypothesisPending ? <span className='geo-carnet__meta'>Mise à jour…</span> : undefined}
                </div>
            ) : undefined}
        </div>
    );
});

interface NewNoteSectionProps {
    content: string;
    noteType: GeocacheNoteType;
    isCreating: boolean;
    imageSupport?: NoteImageSupport;
    onContentChange: (value: string) => void;
    onTypeChange: (value: GeocacheNoteType) => void;
    onCreate: () => void;
}

const NewNoteSection = React.memo(function NewNoteSection(props: NewNoteSectionProps): React.JSX.Element {
    const isDisabled = props.isCreating || props.content.trim().length === 0;
    const charCount = props.content.length;

    return (
        <div className='geo-carnet__new'>
            <TypeSelect
                id='note-type-new'
                label='Type de note'
                value={props.noteType}
                onChange={props.onTypeChange}
                disabled={props.isCreating}
            />
            <NotesMarkdownEditor
                imageSupport={props.imageSupport}
                value={props.content}
                onChange={props.onContentChange}
                onKeyDown={event => {
                    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter' && !isDisabled) {
                        event.preventDefault();
                        props.onCreate();
                    }
                }}
                placeholder='Ajouter une nouvelle note en Markdown... (Ctrl+Entrée pour ajouter)'
                rows={3}
                disabled={props.isCreating}
                previewKeyPrefix='note-new'
                footer={
                    <div className='geo-carnet__new-footer'>
                        <span className='geo-carnet__meta'>
                            {charCount} caractère{charCount !== 1 ? 's' : ''}
                        </span>
                        <button
                            onClick={props.onCreate}
                            disabled={isDisabled}
                            className='geo-carnet__action geo-carnet__action--primary'
                        >
                            <span className={`codicon ${props.isCreating ? 'codicon-loading codicon-modifier-spin' : 'codicon-add'}`} aria-hidden='true' />
                            {props.isCreating ? 'Création…' : 'Ajouter'}
                        </button>
                    </div>
                }
            />
        </div>
    );
});

type HypothesisStatusFilter = 'all' | 'in-progress' | 'validated' | 'rejected';

const HYPOTHESIS_STATUS_FILTERS: ReadonlyArray<{ id: HypothesisStatusFilter; label: string; match: (t: string) => boolean }> = [
    { id: 'all', label: 'Tous les états', match: () => true },
    { id: 'in-progress', label: 'En cours', match: t => t === 'hypothesis' },
    { id: 'validated', label: 'Validées', match: t => t === 'hypothesis_validated' },
    { id: 'rejected', label: 'Écartées', match: t => t === 'hypothesis_rejected' },
];

function historyItemKind(item: GeocacheNoteHistoryItem): { icon: string; label: string } {
    if (item.kind === 'gc_note') {
        return { icon: 'codicon-cloud', label: 'Note Geocaching.com' };
    }
    const typeLabel = noteKind({ note_type: item.note_type, source: item.source }).label;
    return item.kind === 'note_delete'
        ? { icon: 'codicon-trash', label: `Note supprimée — ${typeLabel}` }
        : { icon: 'codicon-history', label: `Ancienne version — ${typeLabel}` };
}

function historyExcerpt(content: string): string {
    const flat = (content || '').replace(/\s+/g, ' ').trim();
    return flat.length > 140 ? `${flat.slice(0, 140)}…` : flat;
}

interface HistorySectionProps {
    items: GeocacheNoteHistoryItem[];
    expanded: boolean;
    isLoading: boolean;
    restoringId?: number;
    onToggle: () => void;
    onRestore: (item: GeocacheNoteHistoryItem) => void;
}

function HistorySection(props: HistorySectionProps): React.JSX.Element {
    return (
        <section className='geo-carnet__history' aria-label='Historique des versions'>
            <button
                type='button'
                className='geo-carnet__history-toggle'
                onClick={props.onToggle}
                aria-expanded={props.expanded}
            >
                <span className={`codicon ${props.expanded ? 'codicon-chevron-down' : 'codicon-chevron-right'}`} aria-hidden='true' />
                <span className='codicon codicon-history' aria-hidden='true' />
                <span>Historique des versions</span>
                {props.items.length > 0 ? <span className='geo-carnet__history-count'>{props.items.length}</span> : undefined}
            </button>
            {props.expanded ? (
                <div className='geo-carnet__history-body'>
                    {props.isLoading && props.items.length === 0 ? (
                        <span className='geo-carnet__meta'>
                            <span className='codicon codicon-loading codicon-modifier-spin' aria-hidden='true' /> Chargement…
                        </span>
                    ) : props.items.length === 0 ? (
                        <span className='geo-carnet__meta'>
                            Aucune version archivée. Les versions écrasées ou supprimées seront conservées ici.
                        </span>
                    ) : (
                        props.items.map(item => {
                            const kind = historyItemKind(item);
                            const isRestoring = props.restoringId === item.id;
                            return (
                                <div key={`${item.kind}-${item.id}`} className='geo-carnet__history-item'>
                                    <div className='geo-carnet__history-item-head'>
                                        <span className={`codicon ${kind.icon}`} aria-hidden='true' />
                                        <span className='geo-carnet__history-item-label'>{kind.label}</span>
                                        <span className='geo-carnet__meta'>{formatRelativeDateTime(item.created_at)}</span>
                                    </div>
                                    <div className='geo-carnet__history-excerpt' title={item.content}>
                                        {historyExcerpt(item.content)}
                                    </div>
                                    <div>
                                        <button
                                            type='button'
                                            className='geo-carnet__action geo-carnet__action--labelled'
                                            disabled={props.restoringId !== undefined}
                                            title={item.kind === 'gc_note'
                                                ? 'Renvoyer cette version vers Geocaching.com (la version actuelle sera archivée)'
                                                : item.kind === 'note_delete' || !item.note_exists
                                                    ? 'Recréer cette note dans le carnet'
                                                    : 'Remettre ce contenu dans la note (le contenu actuel sera archivé)'}
                                            onClick={() => props.onRestore(item)}
                                        >
                                            <span className={`codicon ${isRestoring ? 'codicon-loading codicon-modifier-spin' : 'codicon-discard'}`} aria-hidden='true' />
                                            {isRestoring ? 'Restauration…' : 'Restaurer'}
                                        </button>
                                    </div>
                                </div>
                            );
                        })
                    )}
                </div>
            ) : undefined}
        </section>
    );
}

export function GeocacheNotesView(props: GeocacheNotesViewProps): React.JSX.Element {
    const [categoryFilter, setCategoryFilter] = React.useState<Category | 'all'>('all');
    const [coordinateMenu, setCoordinateMenu] = React.useState<{ coordinate: NoteCoordinate; x: number; y: number } | undefined>(undefined);
    const closeCoordinateMenu = React.useCallback(() => setCoordinateMenu(undefined), []);
    const handleCoordinateClick = React.useCallback<CoordinateClickHandler>((coordinate, event) => {
        setCoordinateMenu({ coordinate, x: event.clientX, y: event.clientY });
    }, []);
    const handleCopyCoordinate = React.useCallback((coordinate: NoteCoordinate) => {
        if (typeof navigator !== 'undefined' && navigator.clipboard) {
            void navigator.clipboard.writeText(coordinate.raw).catch(() => undefined);
        }
        closeCoordinateMenu();
    }, [closeCoordinateMenu]);
    const [hypStatusFilter, setHypStatusFilter] = React.useState<HypothesisStatusFilter>('all');
    const [query, setQuery] = React.useState('');

    const personalNoteTimestamp = getPersonalNoteTimestamp(
        props.gcPersonalNoteSyncedAt,
        props.gcPersonalNoteLastPushedAt
    );

    const counts = new Map<Category, number>();
    for (const note of props.notes) {
        const cat = categoryOf(note);
        counts.set(cat, (counts.get(cat) ?? 0) + 1);
    }

    const hypStatus = HYPOTHESIS_STATUS_FILTERS.find(f => f.id === hypStatusFilter) ?? HYPOTHESIS_STATUS_FILTERS[0];
    const isFiltered = categoryFilter !== 'all' || hypStatusFilter !== 'all' || query.trim().length > 0;
    const visibleNotes = props.notes.filter(note =>
        // La note en cours d'édition reste montée quel que soit le filtre :
        // filtrer ne doit jamais faire perdre une saisie.
        props.editingNoteId === note.id
        || ((categoryFilter === 'all' || categoryOf(note) === categoryFilter)
            && (categoryFilter !== 'hypothesis' || hypStatus.match(note.note_type))
            && noteMatchesQuery(note, query)));

    const clearFilters = (): void => {
        setCategoryFilter('all');
        setHypStatusFilter('all');
        setQuery('');
    };

    return (
        <div className='geo-carnet'>
            <header className='geo-carnet__head'>
                <div className='geo-carnet__head-row'>
                    <h3 className='geo-carnet__title'>Carnet de résolution</h3>
                    {props.activeTab === 'current' && props.geocacheId ? (
                        <button
                            onClick={props.onExportNotes}
                            className='geo-carnet__action'
                            title='Exporter le carnet de cette cache en JSON (sauvegarde réimportable)'
                            aria-label='Exporter le carnet'
                        >
                            <span className='codicon codicon-export' aria-hidden='true' />
                        </button>
                    ) : undefined}
                </div>
                {props.geocacheCode || props.geocacheName ? (
                    <div className='geo-carnet__subtitle'>
                        {props.geocacheCode}{props.geocacheCode && props.geocacheName ? ' · ' : ''}{props.geocacheName}
                    </div>
                ) : undefined}
            </header>

            <div className='geo-carnet__tabs' role='tablist'>
                <button
                    role='tab'
                    aria-selected={props.activeTab === 'current'}
                    className={`geo-carnet__tab${props.activeTab === 'current' ? ' geo-carnet__tab--active' : ''}`}
                    onClick={() => props.onTabChange('current')}
                >
                    Géocache
                </button>
                <button
                    role='tab'
                    aria-selected={props.activeTab === 'global'}
                    className={`geo-carnet__tab${props.activeTab === 'global' ? ' geo-carnet__tab--active' : ''}`}
                    onClick={() => props.onTabChange('global')}
                >
                    Toutes les caches
                </button>
            </div>

            {props.activeTab === 'global' ? (
                <GlobalNotesView
                    notes={props.globalNotes}
                    isLoading={props.isLoadingGlobal}
                    onOpenGeocache={props.onOpenGeocache}
                    onCreateWaypointAtCoordinate={props.onGlobalCreateWaypoint}
                    onSetCorrectedCoordinates={props.onGlobalSetCorrected}
                    onRefresh={props.onRefreshGlobal}
                    onExport={props.onExportAllNotes}
                    onImport={props.onImportNotes}
                />
            ) : !props.geocacheId ? (
                renderEmptyState()
            ) : (
            <>
            <NewNoteSection
                content={props.newNoteContent}
                noteType={props.newNoteType}
                isCreating={props.isCreating}
                imageSupport={props.imageSupport}
                onContentChange={props.onNewNoteContentChange}
                onTypeChange={props.onNewNoteTypeChange}
                onCreate={props.onCreateNote}
            />

            <div className='geo-carnet__filters'>
                <label className='geo-carnet__field' htmlFor='carnet-filter-category'>
                    <span className='geo-carnet__field-label'>Catégorie</span>
                    <select
                        id='carnet-filter-category'
                        className='geo-carnet__select'
                        value={categoryFilter}
                        onChange={e => {
                            setCategoryFilter(e.target.value as Category | 'all');
                            setHypStatusFilter('all');
                        }}
                    >
                        <option value='all'>Toutes ({props.notes.length})</option>
                        {CATEGORIES.map(c => {
                            const n = counts.get(c.id) ?? 0;
                            // « Système » n'apparaît que s'il existe de telles notes.
                            if (c.id === 'system' && n === 0) { return undefined; }
                            return <option key={c.id} value={c.id}>{c.label} ({n})</option>;
                        })}
                    </select>
                </label>
                {categoryFilter === 'hypothesis' ? (
                    <label className='geo-carnet__field' htmlFor='carnet-filter-status'>
                        <span className='geo-carnet__field-label'>État</span>
                        <select
                            id='carnet-filter-status'
                            className='geo-carnet__select'
                            value={hypStatusFilter}
                            onChange={e => setHypStatusFilter(e.target.value as HypothesisStatusFilter)}
                        >
                            {HYPOTHESIS_STATUS_FILTERS.map(f => <option key={f.id} value={f.id}>{f.label}</option>)}
                        </select>
                    </label>
                ) : undefined}
                <label className='geo-carnet__field geo-carnet__field--grow' htmlFor='carnet-filter-query'>
                    <span className='geo-carnet__field-label'>Recherche</span>
                    <input
                        id='carnet-filter-query'
                        className='geo-carnet__input'
                        type='search'
                        placeholder='Rechercher dans le carnet'
                        value={query}
                        onChange={e => setQuery(e.target.value)}
                    />
                </label>
                {isFiltered ? (
                    <button className='geo-carnet__action geo-carnet__action--labelled' onClick={clearFilters}>
                        <span className='codicon codicon-clear-all' aria-hidden='true' /> Effacer les filtres
                    </button>
                ) : undefined}
            </div>

            <div className='geo-carnet__list' role='list'>
                {props.isLoading && props.notes.length === 0 ? (
                    <LoadingState message='Chargement des notes…' />
                ) : props.notes.length === 0 ? (
                    <EmptyState icon='fa-sticky-note' title='Aucune note pour cette géocache' />
                ) : visibleNotes.length === 0 ? (
                    <EmptyState icon='fa-filter' title='Aucune note ne correspond aux filtres' />
                ) : (
                    visibleNotes.map(note => {
                        const isEditing = props.editingNoteId === note.id;
                        return (
                            <NoteItem
                                key={note.id}
                                note={note}
                                isEditing={isEditing}
                                isSyncing={props.syncingNoteId === note.id}
                                isHypothesisPending={props.hypothesisPendingNoteId === note.id}
                                statusBusy={props.hypothesisPendingNoteId !== undefined}
                                editLocked={props.editingNoteId !== undefined}
                                isSavingEdit={props.isSavingEdit && isEditing}
                                editingContent={isEditing ? props.editingContent : ''}
                                editingType={isEditing ? props.editingType : 'user'}
                                onStartEdit={props.onStartEdit}
                                onDeleteNote={props.onDeleteNote}
                                onTogglePinNote={props.onTogglePinNote}
                                imageSupport={props.imageSupport}
                                onSyncNoteToGeocaching={props.onSyncNoteToGeocaching}
                                onEditingContentChange={props.onEditingContentChange}
                                onEditingTypeChange={props.onEditingTypeChange}
                                onCancelEdit={props.onCancelEdit}
                                onSaveEdit={props.onSaveEdit}
                                onHypothesisStatus={props.onHypothesisStatus}
                                onCoordinateClick={handleCoordinateClick}
                            />
                        );
                    })
                )}
            </div>

            <section className='geo-carnet__gc' aria-label='Note personnelle Geocaching.com'>
                <div className='geo-carnet__gc-head'>
                    <div className='geo-carnet__section-title'>Note Geocaching.com</div>
                    <button
                        onClick={props.onSyncFromGeocaching}
                        disabled={props.isSyncingFromGc}
                        className='geo-carnet__action geo-carnet__action--labelled'
                        title='Importer la note personnelle depuis Geocaching.com'
                    >
                        <span className={`codicon ${props.isSyncingFromGc ? 'codicon-loading codicon-modifier-spin' : 'codicon-cloud-download'}`} aria-hidden='true' />
                        {props.isSyncingFromGc ? 'Synchronisation…' : 'Importer note GC.com'}
                    </button>
                    {!props.isEditingGcNote ? (
                        <button
                            onClick={props.onStartEditGcNote}
                            disabled={props.isSavingGcNote || props.isSyncingFromGc}
                            className='geo-carnet__action geo-carnet__action--labelled'
                            title='Éditer et envoyer la note vers Geocaching.com'
                            aria-label='Éditer la note Geocaching.com'
                        >
                            <span className='codicon codicon-edit' aria-hidden='true' />
                            <span>Éditer</span>
                        </button>
                    ) : undefined}
                </div>
                {props.isEditingGcNote ? (
                    <NotesMarkdownEditor
                        value={props.editingGcNoteContent}
                        onChange={props.onEditingGcNoteContentChange}
                        onKeyDown={event => {
                            if (event.key === 'Escape') {
                                event.preventDefault();
                                props.onCancelEditGcNote();
                            } else if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
                                event.preventDefault();
                                props.onSaveGcNote();
                            }
                        }}
                        autoFocus={true}
                        rows={5}
                        disabled={props.isSavingGcNote}
                        placeholder='Contenu de la note Geocaching.com en Markdown (vide pour effacer)...'
                        previewKeyPrefix='gc-note-edit'
                        footer={
                            <div className='geo-carnet__edit-footer'>
                                <span className='geo-carnet__meta'>
                                    {props.editingGcNoteContent.length} / {GC_PERSONAL_NOTE_MAX_CHARS} caractères
                                </span>
                                <div className='geo-carnet__edit-buttons'>
                                    <button
                                        onClick={props.onCancelEditGcNote}
                                        className='geo-carnet__action geo-carnet__action--labelled'
                                    >
                                        Annuler
                                    </button>
                                    <button
                                        onClick={props.onSaveGcNote}
                                        disabled={props.isSavingGcNote || props.editingGcNoteContent.length > GC_PERSONAL_NOTE_MAX_CHARS}
                                        className='geo-carnet__action geo-carnet__action--primary'
                                    >
                                        <span className={`codicon ${props.isSavingGcNote ? 'codicon-loading codicon-modifier-spin' : 'codicon-cloud-upload'}`} aria-hidden='true' />
                                        {props.isSavingGcNote ? 'Envoi…' : 'Envoyer vers GC.com'}
                                    </button>
                                </div>
                            </div>
                        }
                    />
                ) : (
                    <>
                        <div className='geo-carnet__gc-note' data-gc-note='true'>
                            {props.gcPersonalNote && props.gcPersonalNote.trim().length > 0
                                ? renderLogMarkdown(props.gcPersonalNote, 'gc-note', { onCoordinateClick: handleCoordinateClick })
                                : 'Aucune note personnelle trouvée sur Geocaching.com.'}
                        </div>
                        {personalNoteTimestamp ? (
                            <div className='geo-carnet__meta'>
                                {personalNoteTimestamp}
                            </div>
                        ) : undefined}
                    </>
                )}
            </section>

            <HistorySection
                items={props.historyItems}
                expanded={props.historyExpanded}
                isLoading={props.isLoadingHistory}
                restoringId={props.restoringHistoryId}
                onToggle={props.onToggleHistory}
                onRestore={props.onRestoreHistoryItem}
            />
            {coordinateMenu ? (
                <CoordinateMenu
                    coordinate={coordinateMenu.coordinate}
                    x={coordinateMenu.x}
                    y={coordinateMenu.y}
                    onCopy={() => handleCopyCoordinate(coordinateMenu.coordinate)}
                    onCreateWaypoint={() => { props.onCreateWaypointAtCoordinate(coordinateMenu.coordinate); closeCoordinateMenu(); }}
                    onSetCorrected={() => { props.onSetCorrectedCoordinates(coordinateMenu.coordinate); closeCoordinateMenu(); }}
                    onClose={closeCoordinateMenu}
                />
            ) : undefined}
            </>
            )}
        </div>
    );
}
