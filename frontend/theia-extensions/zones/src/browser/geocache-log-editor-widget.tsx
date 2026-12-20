import * as React from '@theia/core/shared/react';
import { injectable, inject } from '@theia/core/shared/inversify';
import { ReactWidget } from '@theia/core/lib/browser/widgets/react-widget';
import { MessageService } from '@theia/core';
import { ConfirmDialog, Message, StatefulWidget, StorageService } from '@theia/core/lib/browser';
import { PreferenceService } from '@theia/core/lib/common/preferences/preference-service';
import { GeoAppAiExecutionService } from './geoapp-ai-execution-service';
import { BatchAiBar } from './log-editor/batch-ai-bar';
import { DraftBanner } from './log-editor/draft-banner';
import { GeocacheLogEditorGeocachesTable } from './log-editor/geocaches-table';
import { OutingPlanService } from './outing-plan-service';
import { OutingPlanCacheFlags } from './outing-plan-types';
import { GeoAppWidgetEventsService } from './geoapp-widget-events-service';
import {
    buildFieldNotes as buildFieldNotesPure,
    buildSubmissionSummaryNode as buildSubmissionSummaryNodePure,
    confirmSubmission as confirmSubmissionPure,
    escapeFieldNotesText,
    formatVisitedIso,
    newSubmitOperationId,
    submitOneLog,
    uploadOneLogImage as uploadOneLogImagePure,
    type SubmitLogResult,
} from './log-editor/log-submit-service';
import { MemoizedFragment } from './log-editor/memoized-fragment';
import { VirtualizedList } from './virtualized-list';
import {
    buildPatternsIndex,
    getBuiltinPatterns,
    getCacheCountForIndex,
    getLogTypeForGeocache as getLogTypeForGeocachePure,
    resolveAllPatterns as resolveAllPatternsPure,
    resolvePatternValue,
    type PatternResolutionContext,
} from './log-editor/pattern-resolver';
import {
    computeFinalLengthStats as computeFinalLengthStatsPure,
    resolveAllPatternsCached,
    resolvePatternValueCached,
} from './log-editor/pattern-resolution-cache';
import {
    addImagesToList,
    computeImagesUploadResult,
    createSelectedImagesFromFiles,
    generateImageId,
    getOrCreatePreviewUrl,
    markImageUploading,
    releaseUnusedPreviewUrls as releaseUnusedPreviewUrlsPure,
    removeImageFromList,
    resetImageForUpload,
} from './log-editor/image-manager';
import {
    CLOSE_EDITOR_AFTER_SUBMIT_PREF,
    buildCloseAfterSubmitMessage,
    buildLogSubmissionPayload,
    buildMissingTextWarning,
    buildStopMessage,
    buildSubmitSummaryMessage,
    buildTooLongTextWarning,
    shouldCloseEditorAfterSubmit,
    validateSubmissionTexts,
} from './log-editor/submission-orchestrator';
import { SubmitProgress } from './log-editor/submit-progress';
import {
    ALREADY_FOUND_ACCENT,
    ALREADY_FOUND_ROW_BACKGROUND,
    DEFAULT_TRANSLATION_NOTICE,
    DNF_ACCENT,
    DNF_ROW_BACKGROUND,
    GC_LOG_MAX_LENGTH,
    IMAGE_FAILURE_SEND,
    IMAGE_FAILURE_SEND_ALL,
    IMAGE_FAILURE_SKIP,
    JUST_LOGGED_ACCENT,
    JUST_LOGGED_ROW_BACKGROUND,
    PATTERN_AUTOCOMPLETE_DELAY_MS,
} from './log-editor/constants';
import {
    getLogTypeLabel as getLogTypeLabelPure,
    isPendingDnf as isPendingDnfPure,
    sanitizeLogTypeForGeocache,
    todayIsoDate,
} from './log-editor/helpers';
import {
    AiRewriteJob,
    GeocacheListItem,
    GpsVisitHint,
    ImageUploadStatus,
    ImagesUploadResult,
    LogDraft,
    LogEditorPrefill,
    LogHistoryEntry,
    LogTextPattern,
    LogTypeValue,
    PatternSuggestion,
    ProblemCategory,
    ProblemReport,
    ProblemReportsRecord,
    ProblemSubmitStatus,
    SelectedLogImage,
    SubmissionStatus,
} from './log-editor/types';
import {
    PROBLEM_TEXTS_PREF,
    defaultProblemText,
    describePendingProblems,
    describeProblemOutcome,
    isProblemPending,
    sanitizeProblemReports,
    submitProblemReport,
    validateProblemReports,
} from './log-editor/problem-report';
import { ProblemReportsSection } from './log-editor/problem-reports-section';
import {
    buildDraftFromState,
    buildHistoryEntry,
    computeDraftApplication,
    computeHistoryApplication,
    computeNextHistoryCursor,
    deleteDraftFromStorage,
    getDraftKey as getDraftKeyPure,
    getLogHistoryMaxItems as getLogHistoryMaxItemsPure,
    LOG_DRAFTS_STORAGE_KEY,
    hasDraftWorthSaving as hasDraftWorthSavingPure,
    loadLogHistory,
    persistDraftToStorage,
    pickKnownGeocacheValues as pickKnownGeocacheValuesPure,
    pruneDrafts as pruneDraftsPure,
    readDrafts as readDraftsPure,
} from './log-editor/log-history-store';
import { formatFavoritePercent as formatFavoritePercentPure } from './favorite-percent';
import {
    fetchGeocachesBatch,
    fetchUserStats,
    refreshUserStats,
    toGeocacheListItem as toGeocacheListItemPure,
} from './log-editor/geocache-loader';
import { getLogAiSubjectId, NoLanguageModelError } from './log-editor/log-ai-common';
import { GeoAppAiExecutionBadge } from './geoapp-ai-execution-badge';
import { LogTranslationMode, translateLogWithAi as translateLogWithAiPure } from './log-editor/log-translator';
import {
    DEFAULT_LOG_IMPROVEMENT_MODE,
    LogImprovementMode,
    getLogImprovementMode,
    improveLogWithAi as improveLogWithAiPure,
    isLogImprovementMode,
} from './log-editor/log-improver';
import { LexiconEntry, resolveLexicon } from './geocaching-lexicon';
import { PerCacheBlock } from './log-editor/per-cache-block';
import { TrackablesSection } from './log-editor/trackables-section';
import { GeocacheTrackablesSection } from './geocache-trackables-section';
import { AdvancedFilterClause } from './geocache-filter-shared';
import {
    InventoryTrackable,
    PlannedDrop,
    TRACKABLE_AUTO_VISIT_PREF,
    TRACKABLE_INVENTORY_MAX_AGE_SECONDS,
    TrackableAction,
    TrackableBatchContext,
    TrackableDropResult,
    TrackableDropTracker,
    TrackableHistoryRecord,
    TrackablePayloadEntry,
    TrackableQuickFilter,
    TrackableSelection,
    buildTrackableDropOutcomeLines,
    buildTrackableSubmitSnapshot,
    buildTrackableSummaryLines,
    canCarryTrackables,
    describeInventorySync,
    describeTrackablesForGeocache,
    dropTargetCandidates,
    resolveDropTarget,
    summarizeTrackableSelection,
    trackableSelectionOverrides,
    trackablesForGeocache,
    validateTrackableSelection,
    withDefaultActions,
} from './log-editor/trackables';
import { LogEditorHeader } from './log-editor/log-editor-header';
import { SubmitActions } from './log-editor/submit-actions';
import { PatternsSection } from './log-editor/patterns-section';
import { GlobalLogEditor } from './log-editor/global-log-editor';
import {
    addPatternToList,
    createPattern,
    deletePatternFromList,
    loadCustomPatterns,
    saveCustomPatterns,
    updatePatternInList,
} from './log-editor/pattern-store';
import {
    applySuggestionToText,
    buildPatternSuggestions,
    findPatternTokenAtCaret as findPatternTokenAtCaretPure,
    getAutocompletePosition,
} from './log-editor/pattern-autocomplete';
import {
    clampSelection,
    computeMarkdownFormatEdit,
    computeMarkdownPrefixEdit,
    computePrefixSelection,
    detectCaretFormat,
    escapeHtml as escapeHtmlPure,
} from './log-editor/markdown-editor-helpers';
import {
    MarkdownFormatKind,
    sanitizeLogUrl,
} from './log-markdown';
import '../../src/browser/style/log-editor-textarea.css';
import '../../src/browser/style/log-editor.css';

@injectable()
export class GeocacheLogEditorWidget extends ReactWidget implements StatefulWidget {
    static readonly ID = 'geocache.logEditor.widget';

    protected readonly legacyLogHistoryLocalStorageKey = 'geoApp.logs.history.v1';
    protected readonly logHistoryStorageKey = 'geoApp.logs.history.v2';
    protected readonly logHistoryMaxItemsPreferenceKey = 'geoApp.logs.history.maxItems';

    protected readonly draftsStorageKey = LOG_DRAFTS_STORAGE_KEY;
    /** Délai d'inactivité avant écriture du brouillon : assez court pour ne rien perdre, assez long pour ne pas écrire à chaque frappe. */
    protected readonly draftAutosaveDelayMs = 1000;
    protected readonly draftsMaxItems = 30;
    protected readonly draftsMaxAgeMs = 90 * 24 * 60 * 60 * 1000;
    protected draftSaveTimer: number | undefined;
    /** Dernier brouillon écrit (hors horodatage), pour ne pas réécrire le stockage à chaque rendu. */
    protected lastPersistedDraftJson: string | undefined;
    /** Coupe l'autosave pendant le chargement/la restauration : un état vide ne doit jamais écraser un brouillon. */
    protected draftAutosaveSuspended = true;
    /** Horodatage du brouillon restauré à l'ouverture, affiché tant que l'utilisateur n'a pas fermé le bandeau. */
    protected restoredDraftAt: string | undefined;

    protected geocacheIds: number[] = [];
    protected geocaches: GeocacheListItem[] = [];
    /** Signaux de la dernière analyse IA de sortie, par code GC : badges du tableau. */
    protected outingFlags: Record<string, OutingPlanCacheFlags> = {};
    protected outingPlanSubscribed = false;
    /** Pré-remplissage venu des visites GPS, appliqué une fois les géocaches chargées. */
    protected prefill: LogEditorPrefill | undefined;
    /** Ce que le GPS a noté, par géocache : aide-mémoire du tableau et des blocs. */
    protected gpsVisits: Record<number, GpsVisitHint> = {};
    /** Heures de visite pour `@visit_time` : référence stable, elle entre dans la signature du cache de résolution. */
    protected perCacheVisitTime: Record<number, string> = {};
    /** Signalements (Needs Maintenance / Needs Archived) : un second log par cache, après le log principal. */
    protected perCacheProblem: Record<number, ProblemReport> = {};
    protected perCacheProblemStatus: Record<number, ProblemSubmitStatus> = {};
    protected perCacheProblemReference: Record<number, string> = {};
    protected perCacheProblemError: Record<number, string | undefined> = {};
    /** Types proposés par le GPS à confirmer (NM sans « Found it ») : l'envoi attend une validation. */
    protected pendingTypeConfirmation: Record<number, true> = {};
    protected isLoading = false;

    protected logDate = todayIsoDate();
    protected logType: LogTypeValue = 'found';

    protected readonly pinnedLogDateStorageKey = 'geoApp.logs.pinnedDate.v1';
    /** Quand la date est épinglée, elle est mémorisée et réappliquée à l'ouverture des logs suivants. */
    protected isLogDatePinned = false;

    protected readonly pinnedLogLanguageStorageKey = 'geoApp.logs.pinnedLanguage.v1';
    protected readonly translationLanguagesPreferenceKey = 'geoApp.logs.translation.languages';
    protected readonly translationDefaultLanguagePreferenceKey = 'geoApp.logs.translation.defaultLanguage';
    protected readonly translationModePreferenceKey = 'geoApp.logs.translation.mode';
    protected readonly translationAddNoticePreferenceKey = 'geoApp.logs.translation.addNotice';
    protected readonly translationNoticeTextPreferenceKey = 'geoApp.logs.translation.noticeText';
    protected readonly translationSeparatorPreferenceKey = 'geoApp.logs.translation.bilingualSeparator';
    protected readonly lexiconEnabledPreferenceKey = 'geoApp.ai.lexicon.enabled';
    protected readonly lexiconEntriesPreferenceKey = 'geoApp.ai.lexicon.entries';

    /** Langue cible de la traduction IA. Résolue au chargement : épinglée, sinon préférence, sinon 1re de la liste. */
    protected logLanguage = '';
    /** Même invariant que la date : la présence de l'entrée en stockage vaut « épinglé ». */
    protected isLogLanguagePinned = false;
    /**
     * Texte d'avant le dernier passage de l'IA, pour le bouton « revenir à l'original ».
     *
     * Une seule mémoire pour la traduction et la correction : les deux réécrivent la même zone,
     * et deux boutons « original » côte à côte demanderaient à l'utilisateur de se souvenir de
     * l'ordre dans lequel il a cliqué.
     */
    protected preAiGlobalText: string | undefined;
    protected preAiPerCacheText: Record<number, string> = {};
    /** Clé de la zone en cours de réécriture ('global' ou l'id de la cache), pour ne pas lancer deux appels. */
    protected aiBusyKey: 'global' | number | undefined;
    /** Ce que l'appel en cours fait au texte : décide lequel des deux boutons montre le spinner. */
    protected aiBusyAction: 'translate' | 'improve' | undefined;
    /** Progression du lot en cours (« traduire » ou « corriger tous les blocs »). */
    protected batchAiProgress: { current: number; total: number } | undefined;
    protected batchAiStopRequested = false;
    /**
     * Menus des deux split buttons (moitié droite). Un de chaque suffit : la barre du texte
     * commun et celle du mode par cache ne sont jamais affichées en même temps.
     */
    protected isLanguageMenuOpen = false;
    protected isImprovementMenuOpen = false;

    protected readonly improvementModeStorageKey = 'geoApp.logs.improvementMode.v1';
    /** Ce que « Corriger » fait au texte. Mémorisé d'une session à l'autre, comme la langue épinglée. */
    protected improvementMode: LogImprovementMode = DEFAULT_LOG_IMPROVEMENT_MODE;

    protected useSameTextForAll = true;
    protected globalText = '';
    protected perCacheText: Record<number, string> = {};
    /**
     * Texte commun tel que recopié dans les zones par cache lors du dernier décochage de
     * « Texte identique ». Sert à distinguer une zone non retouchée (à resynchroniser) d'une
     * zone personnalisée (à conserver). `undefined` = aucune distribution connue.
     */
    protected lastDistributedGlobalText: string | undefined;
    protected perCacheLogType: Record<number, LogTypeValue> = {};
    protected perCacheFavorite: Record<number, boolean> = {};

    protected globalImages: SelectedLogImage[] = [];
    protected perCacheImages: Record<number, SelectedLogImage[]> = {};

    /** Clé de la zone de dépôt actuellement survolée ('global' ou 'cache-<id>'), pour le retour visuel du drag & drop. */
    protected dragOverDropZone: string | undefined;

    /** Object URLs des miniatures, mutualisées par fichier (le même File peut être référencé par plusieurs entrées). */
    protected previewUrlByFile = new Map<File, string>();

    protected isSubmitting = false;
    /** Empêche un second envoi tant que le récapitulatif de confirmation est ouvert. */
    protected isConfirmingSubmit = false;
    protected lastSubmitSummary: { ok: number; failed: number; uncertain: number } | undefined;
    /**
     * Progression de l'envoi en cours. `current` est l'index 1-based de la géocache
     * traitée ; `imagesDone`/`imagesTotal` détaillent l'upload des photos, qui domine
     * le temps d'un lot et sans lequel la barre semblerait bloquée.
     */
    protected submitProgress: {
        current: number;
        total: number;
        gcCode: string;
        imagesDone: number;
        imagesTotal: number;
    } | undefined;
    /** Arrêt demandé par l'utilisateur : la boucle s'interrompt *après* la géocache en cours. */
    protected stopRequested = false;
    protected perCacheSubmitStatus: Record<number, SubmissionStatus> = {};
    protected perCacheSubmitReference: Record<number, string | undefined> = {};
    /** Détail du dernier échec par géocache (photo non envoyée, erreur backend…). */
    protected perCacheSubmitError: Record<number, string | undefined> = {};

    protected globalTextArea: HTMLTextAreaElement | null = null;
    protected perCacheTextAreas: Record<number, HTMLTextAreaElement | null> = {};
    /** Couches de surlignage des @patterns, indexées par `overlayKey` (cf. syncOverlayScroll). */
    protected overlayElements: Record<string, HTMLDivElement | null> = {};
    protected overlayTextareas: Record<string, HTMLTextAreaElement | null> = {};
    protected activeEditor: { type: 'global' } | { type: 'per-cache'; geocacheId: number } | undefined;
    /** Format Markdown sous le curseur, pour allumer le bouton correspondant. */
    protected activeCaretFormat: MarkdownFormatKind | undefined;

    protected pendingSelection:
        | { editor: { type: 'global' } | { type: 'per-cache'; geocacheId: number }; start: number; end: number }
        | undefined;

    protected logHistory: LogHistoryEntry[] = [];
    protected logHistoryCursor: number = -1;
    protected isLoadingHistory = false;

    protected totalFavoritePoints: number = 0;
    protected isFetchingFavoritePoints = false;
    /** Faux tant que le stock de PF n'a pas été confirmé par Geocaching.com. */
    protected favoritePointsKnown = false;
    /** Resynchronisation du stock de PF en tâche de fond en cours. */
    protected isSyncingFavoritePoints = false;
    protected userFindsCount: number = 0;
    protected isRefreshingFindsCount = false;

    protected readonly logPatternsStorageKey = 'geoApp.logs.patterns.v1';
    protected customPatterns: LogTextPattern[] = [];
    /** Liste + index des patterns, reconstruits seulement quand `customPatterns` change. */
    private patternsIndexCache: { source: LogTextPattern[]; all: LogTextPattern[]; names: Set<string> } | undefined;
    /**
     * Résultats de `resolveAllPatterns`, avec la signature des données dont ils dépendent.
     * Tant que la signature ne bouge pas, un même (texte, géocache) donne le même résultat :
     * inutile de refaire la substitution à chaque rendu, ni d'invalider ce cache depuis les
     * vingt endroits qui modifient l'état.
     */
    private patternResolutionCache = new Map<string, string>();
    private patternResolutionSignature: readonly unknown[] = [];
    protected isLoadingPatterns = false;
    protected showPatternManager = false;
    protected editingPattern: LogTextPattern | null = null;
    protected patternNameInput = '';
    protected patternContentInput = '';

    protected patternAutocompleteOpen = false;
    protected patternAutocompleteSuggestions: PatternSuggestion[] = [];
    protected patternAutocompleteActiveIndex = 0;
    protected patternAutocompleteReplaceRange: { start: number; end: number } | null = null;
    protected patternAutocompleteTargetGeocacheId: number | null = null;
    protected patternAutocompletePosition: { top: number; left: number } | null = null;
    /** Timer d'ouverture différée du menu (cf. refreshPatternAutocomplete). */
    private patternAutocompleteTimer: number | undefined;

    /** Aperçus Markdown dépliés, par `keyPrefix` (cf. renderMarkdownPreview). */
    protected openMarkdownPreviews = new Set<string>();

    protected historyDropdownOpen = false;

    /** TBs de mon inventaire (`GET /api/trackables/inventory`), communs à tous les onglets de logs. */
    protected trackableInventory: InventoryTrackable[] = [];
    /** Ce que ce lot fait de chaque TB ; remplacé (jamais muté) pour que la mémoïsation des blocs le voie. */
    protected trackableSelection: TrackableSelection = { actions: {}, dropTargets: {} };
    /**
     * Résultats des dépôts déjà partis dans le lot (confirmé/incertain), conservés
     * dans le brouillon : une reprise après plantage ne doit jamais les rejouer.
     */
    protected trackableDropResults: Record<string, TrackableDropResult> = {};
    protected isTrackablesOpen = false;
    protected isLoadingTrackables = false;
    protected trackablesError: string | undefined;
    protected trackablesNotice: string | undefined;
    protected trackablesLastSyncAt: string | null | undefined;
    protected trackablesFilter = '';
    /** Clauses du panneau « Filtres supplémentaires » de la barre de recherche TB. */
    protected trackablesFilterClauses: AdvancedFilterClause[] = [];
    protected trackablesQuickFilter: TrackableQuickFilter = 'all';
    /**
     * Dernière action de masse, annulable : état précédent des lignes touchées
     * (`undefined` = la ligne n'avait pas de choix explicite). Effacé dès qu'un
     * choix individuel ou un autre « tout mettre à » suit.
     */
    protected trackablesBulkUndo: {
        count: number;
        action: TrackableAction;
        previous: Record<string, TrackableAction | undefined>;
    } | undefined;
    /**
     * Relevé d'inventaire arrivé pendant une confirmation ou un envoi : appliquer
     * en plein lot recalculerait la sélection sous le plan figé — il est mis en
     * attente et appliqué à la fin.
     */
    protected pendingTrackableInventory: { inventory: InventoryTrackable[]; lastSyncAt: string | null } | undefined;
    /**
     * Compteur incrémenté à chaque mutation de l'inventaire ou de la sélection TB.
     * L'instantané de confirmation le mémorise : une différence après le dialogue
     * signifie que le contenu accepté n'est plus le contenu courant → reconfirmation.
     */
    protected trackablesRevision = 0;
    /**
     * « TBs dans cette cache » du lot (actions autonomes, hors champ `trackables`
     * du log) : cache du lot choisie dans le sélecteur, repli de la section.
     */
    protected cacheTrackablesGcCode: string | undefined;
    protected cacheTrackablesCollapsed = false;

    constructor(
        @inject(MessageService) protected readonly messages: MessageService,
        @inject(GeoAppAiExecutionService) protected readonly aiExecutionService: GeoAppAiExecutionService,
        @inject(StorageService) protected readonly storageService: StorageService,
        @inject(PreferenceService) protected readonly preferenceService: PreferenceService,
        @inject(OutingPlanService) protected readonly outingPlanService: OutingPlanService,
        @inject(GeoAppWidgetEventsService) protected readonly widgetEventsService: GeoAppWidgetEventsService,
    ) {
        super();
        this.title.label = 'Logs';
        this.title.caption = 'Édition de logs';
        this.title.closable = true;
        this.title.iconClass = 'fa fa-pencil';
        this.addClass('theia-geocache-log-editor-widget');
        this.toDispose.push(this.aiExecutionService.onDidStartExecution(() => this.update()));
        this.toDispose.push(this.aiExecutionService.onDidFinishExecution(() => this.update()));
    }

    protected getBackendBaseUrl(): string {
        const value = String(this.preferenceService.get('geoApp.backend.apiBaseUrl', 'http://localhost:8000') || 'http://localhost:8000');
        return value.replace(/\/+$/, '');
    }

    protected getLogHistoryMaxItems(): number {
        return getLogHistoryMaxItemsPure(this.preferenceService, this.logHistoryMaxItemsPreferenceKey);
    }

    protected async refreshLogHistory(): Promise<void> {
        this.isLoadingHistory = true;
        this.logHistoryCursor = -1;
        this.update();

        this.logHistory = await loadLogHistory(
            this.storageService,
            this.logHistoryStorageKey,
            this.legacyLogHistoryLocalStorageKey,
            () => this.generateId()
        );

        this.isLoadingHistory = false;
        this.update();
    }

    protected getDraftKey(): string | undefined {
        return getDraftKeyPure(this.geocacheIds);
    }

    protected async readDrafts(): Promise<Record<string, LogDraft>> {
        return readDraftsPure(this.storageService, this.draftsStorageKey);
    }

    /** Le stockage local est partagé avec tout Theia : on ne garde que les brouillons récents. */
    protected pruneDrafts(drafts: Record<string, LogDraft>): Record<string, LogDraft> {
        return pruneDraftsPure(drafts, this.draftsMaxAgeMs, this.draftsMaxItems);
    }

    /**
     * Y a-t-il quelque chose à perdre ? Un onglet ouvert et laissé tel quel ne mérite pas
     * de brouillon : ça ferait réapparaître un bandeau de restauration pour rien.
     */
    protected hasDraftWorthSaving(): boolean {
        if (this.getTrackableSelectionForDraft() !== undefined
            || Object.keys(this.trackableDropResults).length > 0
            || Object.keys(this.perCacheProblem).length > 0
            || Object.keys(this.perCacheProblemStatus).length > 0) {
            return true;
        }
        return hasDraftWorthSavingPure(
            this.globalText,
            this.perCacheText,
            this.perCacheFavorite,
            this.perCacheSubmitStatus,
            this.geocaches,
            this.logType,
            id => this.getLogTypeForGeocacheId(id)
        );
    }

    protected buildDraft(): LogDraft {
        // Les résultats de dépôt doivent survivre même sans choix TB en sélection :
        // sinon une reprise après plantage pourrait renvoyer un dépôt déjà parti.
        const trackablesForDraft = this.getTrackableSelectionForDraft()
            ?? (Object.keys(this.trackableDropResults).length > 0 ? { actions: {}, dropTargets: {} } : undefined);
        const draft = buildDraftFromState(
            this.geocaches,
            this.logDate,
            this.logType,
            this.useSameTextForAll,
            this.globalText,
            this.perCacheText,
            this.perCacheLogType,
            this.perCacheFavorite,
            this.perCacheSubmitStatus,
            this.perCacheSubmitReference,
            this.logLanguage,
            trackablesForDraft,
            this.trackableDropResults
        );
        // Toujours présent, même vide : un signalement retiré ne doit pas revenir
        // depuis le pré-remplissage GPS à la restauration.
        return { ...draft, problems: this.getProblemsRecord() };
    }

    protected getProblemsRecord(): ProblemReportsRecord {
        return {
            reports: { ...this.perCacheProblem },
            status: { ...this.perCacheProblemStatus },
            references: { ...this.perCacheProblemReference },
        };
    }

    /** Programme l'écriture du brouillon ; appelé à chaque rendu, donc volontairement bon marché. */
    protected scheduleDraftSave(): void {
        if (this.draftAutosaveSuspended || this.geocaches.length === 0 || !this.getDraftKey()) {
            return;
        }
        if (this.draftSaveTimer !== undefined) {
            window.clearTimeout(this.draftSaveTimer);
        }
        this.draftSaveTimer = window.setTimeout(() => {
            this.draftSaveTimer = undefined;
            void this.persistDraft();
        }, this.draftAutosaveDelayMs);
    }

    /** Écrit tout de suite un enregistrement en attente (fermeture d'onglet, fin d'envoi). */
    protected flushPendingDraftSave(): void {
        if (this.draftSaveTimer === undefined) {
            return;
        }
        window.clearTimeout(this.draftSaveTimer);
        this.draftSaveTimer = undefined;
        void this.persistDraft();
    }

    protected async persistDraft(): Promise<void> {
        const key = this.getDraftKey();
        if (!key || this.geocaches.length === 0) {
            return;
        }

        try {
            const draft = this.hasDraftWorthSaving() ? this.buildDraft() : undefined;
            const signature = draft ? JSON.stringify({ ...draft, savedAt: '' }) : 'empty';
            if (signature === this.lastPersistedDraftJson) {
                return;
            }

            await persistDraftToStorage(
                this.storageService,
                this.draftsStorageKey,
                key,
                draft,
                this.draftsMaxAgeMs,
                this.draftsMaxItems
            );
            this.lastPersistedDraftJson = signature;
        } catch (e) {
            console.error('[GeocacheLogEditorWidget] persistDraft error', e);
        }
    }

    protected async deleteDraft(): Promise<void> {
        const key = this.getDraftKey();
        if (!key) {
            return;
        }
        if (this.draftSaveTimer !== undefined) {
            window.clearTimeout(this.draftSaveTimer);
            this.draftSaveTimer = undefined;
        }
        try {
            await deleteDraftFromStorage(this.storageService, this.draftsStorageKey, key);
            this.lastPersistedDraftJson = 'empty';
        } catch (e) {
            console.error('[GeocacheLogEditorWidget] deleteDraft error', e);
        }
    }

    /** Ne conserve d'un enregistrement que les clés correspondant aux géocaches réellement chargées. */
    protected pickKnownGeocacheValues<T>(source: Record<number, T> | undefined, isValid: (value: unknown) => value is T): Record<number, T> {
        return pickKnownGeocacheValuesPure(this.geocaches, source, isValid);
    }

    protected applyDraft(draft: LogDraft): void {
        const result = computeDraftApplication(
            draft,
            this.geocaches,
            this.logDate,
            this.logType,
            this.perCacheLogType,
            this.perCacheFavorite,
            this.isLogDatePinned,
            (v): v is string => this.isValidIsoDate(v),
            this.isLogLanguagePinned
        );

        this.logDate = result.logDate;
        if (result.logLanguage !== undefined) {
            this.logLanguage = result.logLanguage;
        }
        this.logType = result.logType;
        this.useSameTextForAll = result.useSameTextForAll;
        this.globalText = result.globalText;
        this.perCacheText = result.perCacheText;
        // Comme pour l'historique : on ignore quels textes ont été personnalisés, donc aucun marqueur de distribution.
        this.lastDistributedGlobalText = undefined;
        this.perCacheLogType = result.perCacheLogType;
        this.perCacheFavorite = result.perCacheFavorite;
        this.perCacheSubmitStatus = result.perCacheSubmitStatus;
        this.perCacheSubmitReference = result.perCacheSubmitReference;
        if (draft.problems) {
            const problems = sanitizeProblemReports(draft.problems, new Set(this.geocaches.map(gc => gc.id)));
            this.perCacheProblem = problems.reports;
            this.perCacheProblemStatus = problems.status;
            this.perCacheProblemReference = problems.references;
        }
        if (result.trackables) {
            // Overrides par-dessus la sélection courante (défauts déjà appliqués si
            // l'inventaire est chargé — sinon ils le seront au chargement) : jamais
            // de remplacement, sinon les défauts du moment seraient perdus.
            this.trackableSelection = {
                actions: { ...this.trackableSelection.actions, ...result.trackables.actions },
                dropTargets: { ...this.trackableSelection.dropTargets, ...result.trackables.dropTargets },
            };
            this.trackablesRevision += 1;
        }
        if (result.trackableDropResults) {
            // Dépôts déjà partis dans le lot interrompu : la sélection restaurée
            // les a déjà neutralisés (« none »), on garde la trace pour la suite.
            this.trackableDropResults = { ...result.trackableDropResults };
        }
        if (result.trackableDropsCleared) {
            this.trackablesNotice = `Dépôt(s) déjà envoyé(s) ou à vérifier sur Geocaching.com — repassé(s) en « Ne rien faire » : ${result.trackableDropsCleared.join(', ')}.`;
        }

        if (result.reorderedGeocacheIds) {
            this.reorderGeocaches(result.reorderedGeocacheIds);
        }
    }

    protected async restoreDraftIfAny(): Promise<void> {
        const key = this.getDraftKey();
        // Sans géocaches chargées (backend injoignable), on ne touche pas au brouillon : il serait
        // restauré vidé de ses textes, puis réécrit vide par l'autosave.
        if (!key || this.geocaches.length === 0) {
            return;
        }

        let draft: LogDraft | undefined;
        try {
            draft = (await this.readDrafts())[key];
        } catch (e) {
            console.error('[GeocacheLogEditorWidget] restoreDraftIfAny error', e);
            return;
        }
        if (!draft || typeof draft !== 'object') {
            return;
        }

        this.applyDraft(draft);
        this.restoredDraftAt = typeof draft.savedAt === 'string' ? draft.savedAt : undefined;
        this.lastPersistedDraftJson = JSON.stringify({ ...this.buildDraft(), savedAt: '' });
        this.update();
    }

    /** « Repartir de zéro » : on efface la rédaction, jamais les envois déjà effectués. */
    protected discardRestoredDraft(): void {
        this.globalText = '';
        this.perCacheText = {};
        this.lastDistributedGlobalText = undefined;

        const nextTypes: Record<number, LogTypeValue> = {};
        const nextFavorites: Record<number, boolean> = {};
        for (const gc of this.geocaches) {
            nextTypes[gc.id] = sanitizeLogTypeForGeocache(this.logType, gc);
            nextFavorites[gc.id] = false;
        }
        this.perCacheLogType = nextTypes;
        this.perCacheFavorite = nextFavorites;

        // Les choix TB repartent eux aussi aux défauts courants — les statuts de
        // logs déjà envoyés (`perCacheSubmitStatus`) ne sont pas touchés.
        this.trackableSelection = {
            actions: withDefaultActions(this.trackableInventory, {}, this.isTrackableAutoVisit()),
            dropTargets: {},
        };
        this.trackablesRevision += 1;
        this.trackableDropResults = {};

        this.restoredDraftAt = undefined;
        void this.deleteDraft();
        this.update();
    }

    protected onUpdateRequest(msg: Message): void {
        super.onUpdateRequest(msg);
        this.scheduleDraftSave();
    }

    protected onAfterAttach(msg: Message): void {
        super.onAfterAttach(msg);
        // Les layouts sauvegardés avant que ce widget soit exclu de la persistance peuvent
        // encore le recréer : sans `setContext`, il n'aurait rien à afficher. On le referme.
        if (this.geocacheIds.length === 0) {
            this.close();
        }
    }

    /**
     * Jamais persisté : l'onglet serait rouvert vide, son contexte (`geocacheIds`) n'existant
     * qu'à la création. `undefined` = exclu de la sauvegarde du layout (contrat StatefulWidget).
     */
    storeState(): object | undefined {
        return undefined;
    }

    restoreState(_oldState: object): void {
        // Inatteignable : storeState() renvoie toujours undefined, rien n'est relu.
    }

    protected onCloseRequest(msg: Message): void {
        // Dernière chance d'écrire : le widget n'est pas restauré au redémarrage, seul le brouillon l'est.
        this.flushPendingDraftSave();
        this.cancelPatternAutocomplete();
        super.onCloseRequest(msg);
    }

    protected async saveCurrentStateToHistory(trackables?: TrackableHistoryRecord): Promise<void> {
        const entry = buildHistoryEntry(
            () => this.generateId(),
            this.logDate,
            this.useSameTextForAll,
            this.globalText,
            this.perCacheText,
            this.logType,
            this.perCacheLogType,
            this.perCacheFavorite,
            this.logLanguage,
            trackables,
            this.perCacheSubmitStatus
        );
        if (Object.keys(this.perCacheProblem).length > 0) {
            // Informatif, comme le journal TB : jamais réappliqué à la navigation.
            entry.problems = this.getProblemsRecord();
        }

        const maxItems = this.getLogHistoryMaxItems();
        this.logHistory = [entry, ...this.logHistory].slice(0, maxItems);
        await this.storageService.setData(this.logHistoryStorageKey, this.logHistory);
        this.logHistoryCursor = -1;
        this.update();
    }

    protected applyHistoryEntry(entry: LogHistoryEntry): void {
        const result = computeHistoryApplication(entry, this.logType, this.isLogDatePinned, this.isLogLanguagePinned);

        if (result.logDate !== undefined) {
            this.logDate = result.logDate;
        }
        if (result.logLanguage !== undefined) {
            this.logLanguage = result.logLanguage;
        }
        this.useSameTextForAll = result.useSameTextForAll;
        this.globalText = result.globalText;
        this.perCacheText = result.perCacheText;
        // Les textes viennent de l'historique : on ne sait pas lesquels ont été personnalisés,
        // donc on repart sans marqueur de distribution (ils seront tous conservés).
        this.lastDistributedGlobalText = undefined;
        this.logType = result.logType;
        this.perCacheLogType = result.perCacheLogType;
        this.perCacheFavorite = result.perCacheFavorite;

        this.update();
    }

    protected applyHistoryTextOnly(entry: LogHistoryEntry): void {
        if (this.useSameTextForAll) {
            this.globalText = entry.globalText ?? '';
        } else {
            const perCacheValues = entry.perCacheText && typeof entry.perCacheText === 'object'
                ? entry.perCacheText as Record<number, string>
                : {};
            this.perCacheText = perCacheValues;
            this.lastDistributedGlobalText = undefined;
        }
        this.historyDropdownOpen = false;
        this.update();
    }

    protected navigateHistory(delta: number): void {
        const nextCursor = computeNextHistoryCursor(this.logHistoryCursor, delta, this.logHistory.length);
        if (nextCursor === undefined) {
            return;
        }
        this.logHistoryCursor = nextCursor;
        this.applyHistoryEntry(this.logHistory[nextCursor]);
    }

    protected getTodayIsoDate(): string {
        return todayIsoDate();
    }

    protected isValidIsoDate(value: unknown): value is string {
        return typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value);
    }

    /**
     * Restaure la date épinglée si elle existe, sinon repart sur la date du jour.
     * La présence d'une entrée en stockage vaut « épinglé ».
     */
    protected async loadPinnedLogDate(): Promise<void> {
        let pinnedDate: string | undefined;
        try {
            const stored = await this.storageService.getData<{ date?: string } | undefined>(this.pinnedLogDateStorageKey, undefined);
            if (stored && typeof stored === 'object' && this.isValidIsoDate(stored.date)) {
                pinnedDate = stored.date;
            }
        } catch (e) {
            console.error('[GeocacheLogEditorWidget] loadPinnedLogDate error', e);
        }

        this.isLogDatePinned = pinnedDate !== undefined;
        this.logDate = pinnedDate ?? this.getTodayIsoDate();
        this.update();
    }

    protected async persistPinnedLogDate(): Promise<void> {
        try {
            if (this.isLogDatePinned && this.isValidIsoDate(this.logDate)) {
                await this.storageService.setData(this.pinnedLogDateStorageKey, { date: this.logDate });
            } else {
                await this.storageService.setData(this.pinnedLogDateStorageKey, undefined);
            }
        } catch (e) {
            console.error('[GeocacheLogEditorWidget] persistPinnedLogDate error', e);
        }
    }

    protected setLogDate(value: string): void {
        this.logDate = value;
        this.update();
        if (this.isLogDatePinned) {
            void this.persistPinnedLogDate();
        }
    }

    protected toggleLogDatePin(): void {
        this.isLogDatePinned = !this.isLogDatePinned;
        if (!this.isLogDatePinned) {
            this.logDate = this.getTodayIsoDate();
        }
        this.update();
        void this.persistPinnedLogDate();
    }

    // --- Langue de traduction : même mécanique d'épinglage que la date ---

    /** Langues proposées dans le menu déroulant, telles que configurées en préférences. */
    protected getTranslationLanguages(): string[] {
        const raw = this.preferenceService.get<unknown>(this.translationLanguagesPreferenceKey, undefined);
        if (!Array.isArray(raw)) {
            return [];
        }
        return raw
            .filter((entry): entry is string => typeof entry === 'string')
            .map(entry => entry.trim())
            .filter(entry => entry !== '');
    }

    /**
     * Langue à présélectionner quand rien n'est épinglé : la préférence si elle figure dans
     * la liste, sinon la première de la liste, sinon rien (la liste est vide).
     */
    protected getDefaultTranslationLanguage(): string {
        const languages = this.getTranslationLanguages();
        if (languages.length === 0) {
            return '';
        }
        const preferred = (this.preferenceService.get<string>(this.translationDefaultLanguagePreferenceKey, '') || '').trim();
        const match = languages.find(entry => entry.toLowerCase() === preferred.toLowerCase());
        return match ?? languages[0];
    }

    /**
     * Restaure la langue épinglée si elle existe, sinon repart sur la langue par défaut.
     * La présence d'une entrée en stockage vaut « épinglé ».
     */
    protected async loadPinnedLogLanguage(): Promise<void> {
        let pinnedLanguage: string | undefined;
        try {
            const stored = await this.storageService.getData<{ language?: string } | undefined>(this.pinnedLogLanguageStorageKey, undefined);
            if (stored && typeof stored === 'object' && typeof stored.language === 'string' && stored.language.trim() !== '') {
                pinnedLanguage = stored.language.trim();
            }
        } catch (e) {
            console.error('[GeocacheLogEditorWidget] loadPinnedLogLanguage error', e);
        }

        this.isLogLanguagePinned = pinnedLanguage !== undefined;
        this.logLanguage = pinnedLanguage ?? this.getDefaultTranslationLanguage();
        this.update();
    }

    protected async persistPinnedLogLanguage(): Promise<void> {
        try {
            if (this.isLogLanguagePinned && this.logLanguage.trim() !== '') {
                await this.storageService.setData(this.pinnedLogLanguageStorageKey, { language: this.logLanguage });
            } else {
                await this.storageService.setData(this.pinnedLogLanguageStorageKey, undefined);
            }
        } catch (e) {
            console.error('[GeocacheLogEditorWidget] persistPinnedLogLanguage error', e);
        }
    }

    protected setLogLanguage(value: string): void {
        this.logLanguage = value;
        this.isLanguageMenuOpen = false;
        this.update();
        if (this.isLogLanguagePinned) {
            void this.persistPinnedLogLanguage();
        }
    }

    protected toggleLanguageMenu(): void {
        this.isLanguageMenuOpen = !this.isLanguageMenuOpen;
        this.update();
    }

    protected closeLanguageMenu(): void {
        if (!this.isLanguageMenuOpen) {
            return;
        }
        this.isLanguageMenuOpen = false;
        this.update();
    }

    protected toggleLogLanguagePin(): void {
        this.isLogLanguagePinned = !this.isLogLanguagePinned;
        if (!this.isLogLanguagePinned) {
            this.logLanguage = this.getDefaultTranslationLanguage();
        }
        this.isLanguageMenuOpen = false;
        this.update();
        void this.persistPinnedLogLanguage();
    }

    // --- Mode de correction : mémorisé sans épinglage, il n'a pas de « valeur du jour » ---

    /**
     * Restaure le mode choisi à la session précédente.
     *
     * Contrairement à la langue, le mode n'a pas de préférence par défaut à laquelle revenir :
     * c'est une habitude de travail, pas un réglage. Une valeur inconnue (mode retiré depuis)
     * retombe silencieusement sur le défaut.
     */
    protected async loadImprovementMode(): Promise<void> {
        try {
            const stored = await this.storageService.getData<{ mode?: string } | undefined>(this.improvementModeStorageKey, undefined);
            if (stored && typeof stored === 'object' && isLogImprovementMode(stored.mode)) {
                this.improvementMode = stored.mode;
                this.update();
            }
        } catch (e) {
            console.error('[GeocacheLogEditorWidget] loadImprovementMode error', e);
        }
    }

    protected setImprovementMode(mode: LogImprovementMode): void {
        this.improvementMode = mode;
        this.isImprovementMenuOpen = false;
        this.update();
        void this.storageService.setData(this.improvementModeStorageKey, { mode })
            .catch(e => console.error('[GeocacheLogEditorWidget] setImprovementMode error', e));
    }

    protected toggleImprovementMenu(): void {
        this.isImprovementMenuOpen = !this.isImprovementMenuOpen;
        this.update();
    }

    protected closeImprovementMenu(): void {
        if (!this.isImprovementMenuOpen) {
            return;
        }
        this.isImprovementMenuOpen = false;
        this.update();
    }

    protected escapeHtml(value: string): string {
        return escapeHtmlPure(value);
    }

    protected sanitizeUrl(url: string): string | undefined {
        return sanitizeLogUrl(url);
    }

    protected scheduleRestoreSelection(
        editor: { type: 'global' } | { type: 'per-cache'; geocacheId: number },
        start: number,
        end: number,
    ): void {
        this.pendingSelection = { editor, start, end };
        setTimeout(() => {
            const pending = this.pendingSelection;
            if (!pending) {
                return;
            }
            const ta = this.getEditorTextArea(pending.editor);
            if (!ta) {
                return;
            }
            try {
                const clamped = clampSelection(pending.start, pending.end, ta.value.length);
                ta.setSelectionRange(clamped.start, clamped.end);
            } catch {
                // ignore
            }
        }, 0);
    }

    protected applyEditorValue(editor: { type: 'global' } | { type: 'per-cache'; geocacheId: number }, nextValue: string): void {
        if (editor.type === 'global') {
            this.globalText = nextValue;
        } else {
            this.perCacheText = { ...this.perCacheText, [editor.geocacheId]: nextValue };
        }
    }

    protected getEditorValue(editor: { type: 'global' } | { type: 'per-cache'; geocacheId: number }): string {
        return editor.type === 'global' ? this.globalText : (this.perCacheText[editor.geocacheId] ?? '');
    }

    protected getEditorTextArea(editor: { type: 'global' } | { type: 'per-cache'; geocacheId: number }): HTMLTextAreaElement | null {
        return editor.type === 'global' ? this.globalTextArea : (this.perCacheTextAreas[editor.geocacheId] ?? null);
    }

    protected applyMarkdownFormat(kind: MarkdownFormatKind, placeholder: string): void {
        const editor = this.activeEditor;
        if (!editor) {
            this.messages.warn('Clique dans une zone de texte pour appliquer le Markdown.');
            return;
        }

        const ta = this.getEditorTextArea(editor);
        const value = this.getEditorValue(editor);
        const start = ta ? ta.selectionStart : value.length;
        const end = ta ? ta.selectionEnd : value.length;

        const edit = computeMarkdownFormatEdit(value, start, end, kind, placeholder);

        this.applyEditorValue(editor, edit.value);
        this.activeCaretFormat = detectCaretFormat(edit.value, edit.selectionStart);
        this.update();
        this.scheduleSelection(editor, edit.selectionStart, edit.selectionEnd);
    }

    /**
     * Recalcule le format sous le curseur pour allumer le bouton correspondant.
     * Ne redessine que si l'état change, pour ne pas re-rendre à chaque frappe.
     */
    protected refreshCaretFormat(textArea: HTMLTextAreaElement): void {
        const next = detectCaretFormat(textArea.value, textArea.selectionStart ?? 0);
        if (next !== this.activeCaretFormat) {
            this.activeCaretFormat = next;
            this.update();
        }
    }

    protected isEditorActive(section: { type: 'global' } | { type: 'per-cache'; geocacheId: number }): boolean {
        const editor = this.activeEditor;
        if (!editor || editor.type !== section.type) {
            return false;
        }
        return editor.type === 'global' || editor.geocacheId === (section as { geocacheId: number }).geocacheId;
    }

    protected scheduleSelection(
        editor: { type: 'global' } | { type: 'per-cache'; geocacheId: number },
        selectionStart: number,
        selectionEnd: number
    ): void {
        setTimeout(() => {
            const nextTa = this.getEditorTextArea(editor);
            if (!nextTa) {
                return;
            }
            nextTa.focus();
            nextTa.setSelectionRange(selectionStart, selectionEnd);
        }, 0);
    }

    protected applyMarkdownPrefix(prefix: string, placeholder: string): void {
        const editor = this.activeEditor;
        if (!editor) {
            this.messages.warn('Clique dans une zone de texte pour appliquer le Markdown.');
            return;
        }

        const ta = this.getEditorTextArea(editor);
        const value = this.getEditorValue(editor);
        const start = ta ? ta.selectionStart : value.length;
        const end = ta ? ta.selectionEnd : value.length;

        const result = computeMarkdownPrefixEdit(value, start, end, prefix, placeholder);
        this.applyEditorValue(editor, result.value);
        this.update();

        setTimeout(() => {
            const nextTa = this.getEditorTextArea(editor);
            if (!nextTa) {
                return;
            }
            nextTa.focus();
            const sel = computePrefixSelection(result, prefix, placeholder);
            nextTa.setSelectionRange(sel.start, sel.end);
        }, 0);
    }

    /** Géocaches de l'onglet (« Reprendre » du widget Visites GPS retrouve l'onglet par elles). */
    getGeocacheIds(): number[] {
        return [...this.geocacheIds];
    }

    setContext(params: { geocacheIds: number[]; title?: string; prefill?: LogEditorPrefill }): void {
        const ids = (params.geocacheIds || []).filter((v): v is number => typeof v === 'number');
        this.geocacheIds = Array.from(new Set(ids));
        this.prefill = params.prefill;
        this.gpsVisits = params.prefill?.perCacheVisit ?? {};
        this.perCacheVisitTime = Object.fromEntries(
            Object.entries(this.gpsVisits).map(([id, visit]) => [Number(id), visit.time])
        );
        this.perCacheProblem = {};
        this.perCacheProblemStatus = {};
        this.perCacheProblemReference = {};
        this.perCacheProblemError = {};
        this.pendingTypeConfirmation = {};
        this.geocaches = [];
        this.perCacheText = {};
        this.lastDistributedGlobalText = undefined;
        this.perCacheLogType = {};
        this.perCacheFavorite = {};
        this.perCacheSubmitStatus = {};
        this.perCacheSubmitReference = {};
        this.perCacheSubmitError = {};
        this.globalImages = [];
        this.perCacheImages = {};
        this.trackableSelection = { actions: {}, dropTargets: {} };
        this.trackablesRevision += 1;
        this.trackablesFilter = '';
        this.trackablesFilterClauses = [];
        this.trackablesQuickFilter = 'all';
        this.trackablesBulkUndo = undefined;
        this.releaseUnusedPreviewUrls();

        if (params.title) {
            this.title.label = params.title;
        } else if (this.geocacheIds.length === 1) {
            this.title.label = 'Log - 1 géocache';
        } else {
            this.title.label = `Log - ${this.geocacheIds.length} géocaches`;
        }

        this.draftAutosaveSuspended = true;
        this.lastPersistedDraftJson = undefined;
        this.restoredDraftAt = undefined;

        void this.refreshLogHistory();
        void this.fetchFavoritePoints();
        void this.loadPatterns();
        void this.initializeSession();
        this.update();
    }

    /**
     * Date épinglée, géocaches, puis brouillon : l'ordre compte, chaque étape écrase
     * des champs que la suivante doit pouvoir corriger. L'autosave n'est armé qu'à la fin.
     */
    protected async initializeSession(): Promise<void> {
        try {
            await this.loadPinnedLogDate();
            await this.loadPinnedLogLanguage();
            await this.loadImprovementMode();
            await this.loadGeocaches();
            this.applyPrefill();
            await this.restoreDraftIfAny();
            // Après le brouillon : le texte proposé ne l'écrase qu'avec accord.
            if (this.prefill?.perCacheText) {
                void this.applyPreparedText(this.prefill.perCacheText);
            }
            // Après le brouillon : ses choix de TB priment sur les défauts. Pas d'attente : un
            // relevé trop ancien part sur Geocaching.com et ne doit pas bloquer la rédaction.
            void this.loadTrackableInventory('auto');
        } finally {
            this.draftAutosaveSuspended = false;
            this.update();
        }
    }

    /**
     * Visites GPS : date du jour des visites et type de log proposé par cache. Appelé
     * entre le chargement des géocaches (qui assainit les types) et le brouillon (qui
     * l'emporte). La date épinglée n'est pas modifiée : cet onglet suit la date du GPS
     * et ne réépingle rien tant que l'utilisateur ne le demande pas.
     */
    protected applyPrefill(): void {
        const prefill = this.prefill;
        if (!prefill || this.geocaches.length === 0) {
            return;
        }
        if (this.isValidIsoDate(prefill.logDate)) {
            this.logDate = prefill.logDate;
            this.isLogDatePinned = false;
        }
        const nextTypes: Record<number, LogTypeValue> = { ...this.perCacheLogType };
        const problems: Record<number, ProblemReport> = {};
        const toConfirm: Record<number, true> = {};
        for (const gc of this.geocaches) {
            const proposed = prefill.perCacheLogType[gc.id];
            if (proposed) {
                nextTypes[gc.id] = sanitizeLogTypeForGeocache(proposed, gc);
            }
            const visit = prefill.perCacheVisit?.[gc.id];
            if (visit?.hasNm) {
                problems[gc.id] = { category: 'needsMaintenance', text: this.getDefaultProblemText('needsMaintenance') };
            }
            if (visit?.needsConfirmation && nextTypes[gc.id] !== 'skip') {
                toConfirm[gc.id] = true;
            }
        }
        this.perCacheLogType = nextTypes;
        this.perCacheProblem = problems;
        this.pendingTypeConfirmation = toConfirm;
        this.update();
    }

    /**
     * Texte préparé ailleurs (log EarthCoach) : il remplit une zone vide. Un
     * brouillon déjà rédigé n'est remplacé que si l'utilisateur l'accepte.
     */
    async applyPreparedText(perCacheText: Record<number, string>): Promise<void> {
        for (const gc of this.geocaches) {
            const text = perCacheText[gc.id]?.trim();
            if (!text) {
                continue;
            }
            // Une seule géocache avec texte commun : c'est la zone commune qu'on voit.
            const shared = this.useSameTextForAll;
            const current = (shared ? this.globalText : this.perCacheText[gc.id] ?? '').trim();
            if (current === text) {
                continue;
            }
            if (current) {
                const choice = await this.messages.info(
                    `Un brouillon de log existe déjà pour ${gc.gc_code || gc.name}. Le remplacer par le log préparé ?`,
                    'Remplacer',
                    'Garder le brouillon'
                );
                if (choice !== 'Remplacer') {
                    continue;
                }
            }
            if (shared && this.geocaches.length === 1) {
                this.globalText = text;
            } else {
                if (shared) {
                    // Le texte commun vaudrait pour toutes les caches : celui-ci n'en vise qu'une.
                    this.toggleUseSameTextForAll(false);
                }
                this.perCacheText = { ...this.perCacheText, [gc.id]: text };
            }
        }
        this.update();
    }

    protected toggleUseSameTextForAll(checked: boolean): void {
        if (this.useSameTextForAll && !checked) {
            const nextPerCacheText: Record<number, string> = { ...this.perCacheText };
            const nextPerCacheImages: Record<number, SelectedLogImage[]> = { ...this.perCacheImages };

            const globalText = this.globalText;
            const globalImages = this.globalImages;
            const previouslyDistributed = this.lastDistributedGlobalText;
            let customizedKept = 0;

            for (const gc of this.geocaches) {
                const existingText = nextPerCacheText[gc.id] ?? '';
                // Une zone vide, ou restée telle que distribuée au décochage précédent, reçoit le texte commun
                // à jour. Une zone retouchée à la main est conservée : la correction du texte commun ne l'écrase pas.
                const isUntouched = !existingText
                    || (previouslyDistributed !== undefined && existingText === previouslyDistributed);
                if (isUntouched) {
                    nextPerCacheText[gc.id] = globalText;
                } else if (existingText !== globalText) {
                    customizedKept += 1;
                }

                const existingImages = nextPerCacheImages[gc.id] ?? [];
                const existingKeys = new Set(existingImages.map(i => `${i.file.name}:${i.file.size}:${i.file.lastModified}`));
                const additions = globalImages
                    .filter(i => !existingKeys.has(`${i.file.name}:${i.file.size}:${i.file.lastModified}`))
                    .map(i => ({
                        id: this.generateId(),
                        file: i.file,
                        status: 'pending' as ImageUploadStatus,
                    }));

                if (additions.length > 0) {
                    nextPerCacheImages[gc.id] = [...existingImages, ...additions];
                } else {
                    nextPerCacheImages[gc.id] = existingImages;
                }
            }

            this.perCacheText = nextPerCacheText;
            this.perCacheImages = nextPerCacheImages;
            this.lastDistributedGlobalText = globalText;

            if (customizedKept > 0) {
                this.messages.info(customizedKept === 1
                    ? '1 texte personnalisé a été conservé (non remplacé par le texte commun).'
                    : `${customizedKept} textes personnalisés ont été conservés (non remplacés par le texte commun).`);
            }
        }

        this.useSameTextForAll = checked;
        this.update();
    }

    /** Aperçu du texte commun sur une ligne, pour les infobulles des boutons de réapplication. */
    protected getGlobalTextExcerpt(maxLength = 200): string {
        const text = this.globalText.replace(/\s+/g, ' ').trim();
        return text.length > maxLength ? `${text.slice(0, maxLength)}…` : text;
    }

    /** Réapplique le texte commun à une seule géocache, en écrasant sa version personnalisée. */
    protected applyGlobalTextToGeocache(geocacheId: number): void {
        this.perCacheText = { ...this.perCacheText, [geocacheId]: this.globalText };
        this.update();
    }

    /**
     * Réapplique le texte commun à toutes les géocaches pas encore loguées.
     * Demande confirmation quand des textes personnalisés seraient perdus.
     */
    protected async applyGlobalTextToAllGeocaches(): Promise<void> {
        const targets = this.geocaches.filter(gc => !this.isGeocacheSubmittedOk(gc.id));
        if (targets.length === 0) {
            this.messages.info('Aucune géocache à mettre à jour : tous les logs ont été envoyés.');
            return;
        }

        const overwritten = targets.filter(gc => {
            const current = this.perCacheText[gc.id] ?? '';
            return current !== '' && current !== this.globalText;
        }).length;

        if (overwritten > 0) {
            const answer = await this.messages.warn(
                overwritten === 1
                    ? '1 texte personnalisé sera remplacé par le texte commun. Continuer ?'
                    : `${overwritten} textes personnalisés seront remplacés par le texte commun. Continuer ?`,
                'Annuler',
                'Remplacer',
            );
            if (answer !== 'Remplacer') {
                return;
            }
        }

        const next: Record<number, string> = { ...this.perCacheText };
        for (const gc of targets) {
            next[gc.id] = this.globalText;
        }
        this.perCacheText = next;
        // Les zones repartent du texte commun : elles redeviennent « non retouchées ».
        this.lastDistributedGlobalText = this.globalText;
        this.update();
    }

    /** Renvoie (en la créant au besoin) l'object URL de prévisualisation d'un fichier image. */
    protected getPreviewUrl(file: File): string | undefined {
        return getOrCreatePreviewUrl(file, this.previewUrlByFile);
    }

    /** Libère les object URLs des fichiers qui ne sont plus référencés par aucune sélection. */
    protected releaseUnusedPreviewUrls(): void {
        releaseUnusedPreviewUrlsPure(this.previewUrlByFile, this.globalImages, this.perCacheImages);
    }

    protected generateId(): string {
        return generateImageId();
    }

    protected addSelectedImages(files: FileList | File[], target: 'global' | { geocacheId: number }): void {
        const mapped = createSelectedImagesFromFiles(files);
        if (mapped.length === 0) {
            return;
        }

        if (target === 'global') {
            this.globalImages = addImagesToList(this.globalImages, mapped);
        } else {
            const current = this.perCacheImages[target.geocacheId] ?? [];
            this.perCacheImages = { ...this.perCacheImages, [target.geocacheId]: addImagesToList(current, mapped) };
        }
        this.update();
    }

    protected removeSelectedImage(target: 'global' | { geocacheId: number }, imageId: string): void {
        if (target === 'global') {
            this.globalImages = removeImageFromList(this.globalImages, imageId);
        } else {
            const current = this.perCacheImages[target.geocacheId] ?? [];
            this.perCacheImages = { ...this.perCacheImages, [target.geocacheId]: removeImageFromList(current, imageId) };
        }
        this.releaseUnusedPreviewUrls();
        this.update();
    }

    protected getImagesForGeocacheId(geocacheId: number): SelectedLogImage[] {
        return this.useSameTextForAll ? this.globalImages : (this.perCacheImages[geocacheId] ?? []);
    }

    protected setImagesForGeocacheId(geocacheId: number, images: SelectedLogImage[]): void {
        if (this.useSameTextForAll) {
            this.globalImages = images;
        } else {
            this.perCacheImages = { ...this.perCacheImages, [geocacheId]: images };
        }
        this.update();
    }

    protected async uploadOneLogImage(geocacheId: number, img: SelectedLogImage): Promise<SelectedLogImage> {
        return uploadOneLogImagePure(this.getBackendBaseUrl(), geocacheId, img);
    }

    protected async uploadImagesForGeocache(
        geocacheId: number,
        onProgress?: (done: number, total: number) => void
    ): Promise<ImagesUploadResult> {
        const current = this.getImagesForGeocacheId(geocacheId);
        if (current.length === 0) {
            onProgress?.(0, 0);
            return { guids: [], total: 0, failed: 0 };
        }

        let working = [...current];
        if (this.useSameTextForAll) {
            working = working.map(resetImageForUpload);
            this.setImagesForGeocacheId(geocacheId, working);
        }
        for (let i = 0; i < working.length; i += 1) {
            const img = working[i];
            if (img.status === 'ok' && img.imageGuid) {
                continue;
            }
            working[i] = markImageUploading(img);
            this.setImagesForGeocacheId(geocacheId, working);
            onProgress?.(i, working.length);
            const uploaded = await this.uploadOneLogImage(geocacheId, working[i]);
            working[i] = uploaded;
            this.setImagesForGeocacheId(geocacheId, working);
        }
        onProgress?.(working.length, working.length);

        return computeImagesUploadResult(working);
    }

    /**
     * Un log envoyé ne peut pratiquement plus être complété depuis l'app : plutôt que de
     * soumettre silencieusement un log amputé de ses photos, on laisse l'utilisateur trancher.
     * Fermer la notification vaut "ne pas loguer" : la cache reste renvoyable, alors qu'un
     * log incomplet, non.
     */
    protected async askImageFailureDecision(gc: GeocacheListItem, upload: ImagesUploadResult): Promise<'send' | 'send-all' | 'skip'> {
        const count = upload.failed === upload.total
            ? `${upload.failed} photo(s)`
            : `${upload.failed} photo(s) sur ${upload.total}`;
        const answer = await this.messages.warn(
            `${gc.gc_code} : échec de l'envoi de ${count}. Envoyer quand même le log sans ces photos ?`,
            IMAGE_FAILURE_SEND,
            IMAGE_FAILURE_SEND_ALL,
            IMAGE_FAILURE_SKIP
        );
        if (answer === IMAGE_FAILURE_SEND) {
            return 'send';
        }
        if (answer === IMAGE_FAILURE_SEND_ALL) {
            return 'send-all';
        }
        return 'skip';
    }

    /**
     * Tranche le sort des dépôts prévus sur cette géocache après l'issue de son log.
     *
     * - `submitted-ok` : le log est passé, le dépôt est confirmé ;
     * - `skipped` / `failed` : rien n'est parti ou refus certain — le TB reste en main ;
     * - `alreadyLogged` / `ambiguous` : le log distant a pu inclure le dépôt (essai
     *   coupé, timeout) — on tranche sur l'inventaire relu sur le site plutôt que
     *   de supposer. Sans relecture possible, le dépôt reste « uncertain ».
     *
     * Si des dépôts restent non confirmés et que des caches porteuses suivent,
     * l'utilisateur choisit de continuer le lot sans ce dépôt ou de tout arrêter :
     * un dépôt n'est jamais reciblé ni renvoyé automatiquement.
     */
    protected async settleTrackableDrops(
        tracker: TrackableDropTracker,
        gc: GeocacheListItem,
        toSubmit: GeocacheListItem[],
        outcome: 'submitted-ok' | 'skipped' | 'alreadyLogged' | 'ambiguous' | 'failed'
    ): Promise<void> {
        const drops = tracker.dropsFor(gc.id);
        if (drops.length === 0) {
            return;
        }

        if (outcome === 'submitted-ok') {
            for (const drop of drops) {
                tracker.markConfirmed(drop.code);
                this.trackableDropResults[drop.code] = 'confirmed';
            }
        } else if (outcome === 'skipped' || outcome === 'failed') {
            for (const drop of drops) {
                tracker.markFailed(drop.code);
            }
        } else {
            for (const drop of drops) {
                tracker.markUncertain(drop.code);
            }
            const remoteCodes = await this.fetchRemoteInventoryCodes();
            for (const drop of drops) {
                if (remoteCodes === undefined) {
                    // Relecture impossible : l'incertitude persiste dans le bilan et le brouillon.
                    this.trackableDropResults[drop.code] = 'uncertain';
                } else if (remoteCodes.has(drop.code)) {
                    // Encore en inventaire distant : le dépôt n'a pas eu lieu.
                    tracker.markFailed(drop.code);
                } else {
                    tracker.markConfirmed(drop.code);
                    this.trackableDropResults[drop.code] = 'confirmed';
                }
            }
        }

        const pending = drops.filter(drop => tracker.stateOf(drop.code) !== 'confirmed');
        if (pending.length > 0 && this.hasDependentCachesAhead(tracker, gc, toSubmit)) {
            const answer = await this.askDropFailureDecision(pending);
            if (answer === 'stop') {
                this.stopRequested = true;
            }
        }

        if (Object.keys(this.trackableDropResults).length > 0) {
            // Le résultat d'un dépôt entre dans le brouillon tout de suite : un crash
            // en plein lot ne doit pas le faire rejouer à la reprise.
            this.flushPendingDraftSave();
            void this.persistDraft();
        }
    }

    /**
     * Des caches du lot qui portent des TBs restent-elles après celle-ci ? Leur payload
     * affirme l'état « en main » des TBs : elles dépendent du sort des dépôts passés.
     */
    protected hasDependentCachesAhead(
        tracker: TrackableDropTracker,
        gc: GeocacheListItem,
        toSubmit: GeocacheListItem[]
    ): boolean {
        const position = tracker.plan.positions.get(gc.id) ?? -1;
        return toSubmit.some(later =>
            (tracker.plan.positions.get(later.id) ?? -1) > position
            && !this.isGeocacheSubmittedOk(later.id)
            && !this.isGeocacheSkipped(later.id)
            && canCarryTrackables(this.getLogTypeForGeocacheId(later.id)));
    }

    /** « Déjà loguée » ou timeout : le dépôt a pu partir avec — continue-t-on sans lui ? */
    protected async askDropFailureDecision(drops: PlannedDrop[]): Promise<'continue' | 'stop'> {
        const codes = drops.map(drop => `${drop.code} (dépôt prévu dans ${drop.targetGcCode})`).join(', ');
        const answer = await this.messages.warn(
            `${codes} : le dépôt n'est pas confirmé — le TB est peut-être encore en main. ` +
            'Continuer le lot sans ce dépôt, ou arrêter pour vérifier ?',
            'Continuer sans déposer',
            'Arrêter le lot'
        );
        return answer === 'Continuer sans déposer' ? 'continue' : 'stop';
    }

    /** Codes des TBs de l'inventaire relu sur Geocaching.com (undefined si injoignable). */
    protected async fetchRemoteInventoryCodes(): Promise<Set<string> | undefined> {
        try {
            const res = await fetch(`${this.getBackendBaseUrl()}/api/trackables/inventory?refresh=1`, {
                credentials: 'include',
            });
            const body = await res.json().catch(() => undefined);
            if (!res.ok || !body?.success || !Array.isArray(body.trackables)) {
                return undefined;
            }
            return new Set<string>(
                (body.trackables as { reference_code?: unknown }[])
                    .map(tb => tb?.reference_code)
                    .filter((code): code is string => typeof code === 'string')
            );
        } catch (e) {
            console.warn('[GeocacheLogEditorWidget] relecture inventaire distant impossible', e);
            return undefined;
        }
    }

    protected getRemainingFavoritePoints(): number {
        const usedCount = Object.values(this.perCacheFavorite).filter(v => v === true).length;
        return Math.max(0, this.totalFavoritePoints - usedCount);
    }

    /**
     * Vrai tant que le stock de PF n'est pas exploitable : soit il n'a jamais été
     * synchronisé, soit la synchronisation de fond est encore en vol. Les cases
     * « Donner PF » sont alors grisées faute de stock connu, et non parce qu'il
     * serait épuisé — l'infobulle le dit.
     */
    protected isFavoritePointsStockPending(): boolean {
        return this.isSyncingFavoritePoints || this.isFetchingFavoritePoints || !this.favoritePointsKnown;
    }

    protected async fetchFavoritePoints(): Promise<void> {
        if (this.isFetchingFavoritePoints) {
            return;
        }

        this.isFetchingFavoritePoints = true;
        this.update();

        try {
            const stats = await fetchUserStats(this.getBackendBaseUrl());
            this.favoritePointsKnown = stats.awardedFavoritePoints !== undefined;
            this.totalFavoritePoints = stats.awardedFavoritePoints ?? 0;
            this.userFindsCount = stats.findsCount;
        } catch (e) {
            console.error('[GeocacheLogEditorWidget] fetchFavoritePoints error', e);
            this.favoritePointsKnown = false;
            this.totalFavoritePoints = 0;
        } finally {
            this.isFetchingFavoritePoints = false;
            this.update();
        }

        // Le stock mémorisé à la connexion vaut souvent 0 ou rien du tout : sans
        // resynchronisation, toutes les cases « Donner PF » resteraient grisées alors
        // que des points sont disponibles. On va donc les chercher en tâche de fond,
        // sans bloquer l'ouverture de l'éditeur.
        if (!this.favoritePointsKnown || this.totalFavoritePoints <= 0) {
            void this.syncFavoritePoints();
        }
    }

    /**
     * Resynchronise le stock de PF depuis Geocaching.com, en tâche de fond.
     *
     * Ne touche pas au nombre de trouvailles : celui-ci a ses propres règles
     * (cf. `refreshUserFindsCount`, qui doit s'abstenir dès qu'un log de l'onglet
     * est parti). Un échec est silencieux : on reste sur le stock connu.
     */
    protected async syncFavoritePoints(options: { force?: boolean } = {}): Promise<void> {
        if (this.isSyncingFavoritePoints || this.isRefreshingFindsCount) {
            return;
        }

        this.isSyncingFavoritePoints = true;
        this.update();

        try {
            const stats = await refreshUserStats(this.getBackendBaseUrl(), { force: options.force ?? false });
            if (stats.awardedFavoritePoints !== undefined) {
                this.totalFavoritePoints = stats.awardedFavoritePoints;
                this.favoritePointsKnown = true;
            }
        } catch (e) {
            console.error('[GeocacheLogEditorWidget] syncFavoritePoints error', e);
        } finally {
            this.isSyncingFavoritePoints = false;
            this.update();
        }
    }

    /** Vrai si un des textes à envoyer utilise `@cache_count`. */
    protected usesCacheCountPattern(): boolean {
        const regex = /@cache_count(?![a-zA-Z0-9_])/;
        if (this.useSameTextForAll) {
            return regex.test(this.globalText);
        }
        return this.geocaches.some(gc => regex.test(this.perCacheText[gc.id] ?? ''));
    }

    /**
     * Resynchronise le nombre de trouvailles depuis Geocaching.com (scraping du
     * profil), pour que `@cache_count` reparte de la vraie valeur et pas de celle
     * mémorisée au login.
     *
     * Ne fait rien si une cache de cet onglet a déjà été envoyée : le compteur
     * distant inclurait alors ce log, que `getCacheCountForIndex` recompte déjà
     * via la position dans le lot — on numéroterait une trouvaille en trop.
     */
    protected async refreshUserFindsCount(): Promise<void> {
        if (this.isRefreshingFindsCount) {
            return;
        }
        if (Object.values(this.perCacheSubmitStatus).some(status => status === 'ok')) {
            return;
        }

        this.isRefreshingFindsCount = true;
        this.update();

        try {
            const stats = await refreshUserStats(this.getBackendBaseUrl());
            if (stats.findsCount !== undefined) {
                this.userFindsCount = stats.findsCount;
            }
            if (stats.awardedFavoritePoints !== undefined) {
                this.totalFavoritePoints = stats.awardedFavoritePoints;
                this.favoritePointsKnown = true;
            }
        } catch (e) {
            console.error('[GeocacheLogEditorWidget] refreshUserFindsCount error', e);
        } finally {
            this.isRefreshingFindsCount = false;
            this.update();
        }
    }

    /** Convertit une géocache renvoyée par le backend en entrée de liste, ou `undefined`. */
    protected toGeocacheListItem(data: unknown): GeocacheListItem | undefined {
        return toGeocacheListItemPure(data);
    }

    /**
     * Charge les géocaches du contexte en une seule requête (`/api/geocaches/batch`).
     */
    protected async loadGeocaches(): Promise<void> {
        if (!this.geocacheIds.length || this.isLoading) {
            return;
        }

        this.isLoading = true;
        this.update();

        try {
            const result = await fetchGeocachesBatch(
                this.getBackendBaseUrl(),
                this.geocacheIds,
                this.perCacheLogType,
                this.logType
            );

            // Une géocache introuvable ne doit pas empêcher de loguer les autres : elle est
            // signalée et retirée de la liste, là où N requêtes unitaires faisaient tout échouer.
            if (result.missingIds.length > 0) {
                console.warn('[GeocacheLogEditorWidget] géocaches introuvables', result.missingIds);
                this.messages.warn(result.missingIds.length === 1
                    ? `La géocache ${result.missingIds[0]} est introuvable : elle est retirée de la liste.`
                    : `${result.missingIds.length} géocaches sont introuvables (${result.missingIds.join(', ')}) : elles sont retirées de la liste.`);
            }
            if (result.geocaches.length === 0) {
                this.messages.error('Impossible de charger la liste des géocaches.');
            }

            this.geocaches = result.geocaches;
            this.perCacheLogType = result.perCacheLogType;

            if (result.alreadyFound.length > 0 && this.logType === 'found') {
                const codes = result.alreadyFound.map(gc => gc.gc_code).join(', ');
                this.messages.warn(
                    result.alreadyFound.length === 1
                        ? `${codes} est déjà loguée "Found it" : elle est passée sur "Ne pas loguer".`
                        : `${result.alreadyFound.length} géocaches sont déjà loguées "Found it" (${codes}) : elles sont passées sur "Ne pas loguer".`
                );
            }

            const nextFav: Record<number, boolean> = { ...this.perCacheFavorite };
            for (const gc of result.geocaches) {
                if (typeof nextFav[gc.id] !== 'boolean') {
                    nextFav[gc.id] = false;
                }
            }
            this.perCacheFavorite = nextFav;

            // Après le chargement : les drapeaux se demandent par code GC. La liste du
            // log-editor est celle de la sortie du jour, donc celle que l'analyse a vue.
            void this.loadOutingFlags();
        } catch (e) {
            console.error('[GeocacheLogEditorWidget] loadGeocaches error', e);
            this.messages.error('Impossible de charger la liste des géocaches.');
        } finally {
            this.isLoading = false;
            this.update();
        }
    }

    /**
     * Signaux de la dernière analyse de sortie pour les caches de la liste.
     *
     * Silencieux en cas d'échec : les badges sont un confort, et le log-editor a une tâche
     * autrement plus importante à mener à bien.
     */
    /**
     * Abonnement aux changements de plan.
     *
     * Posé à la première demande de drapeaux plutôt que dans le constructeur : ce widget
     * s'instancie pour chaque session de log, et un abonnement par instance non utilisée
     * ne servirait à rien.
     */
    protected ensureOutingPlanSubscription(): void {
        if (this.outingPlanSubscribed) {
            return;
        }
        this.outingPlanSubscribed = true;
        this.toDispose.push(
            this.outingPlanService.onDidChangePlans(() => { void this.loadOutingFlags(); })
        );
    }

    protected async loadOutingFlags(): Promise<void> {
        this.ensureOutingPlanSubscription();
        const codes = this.geocaches.map(gc => gc.gc_code).filter(Boolean);
        if (codes.length === 0) {
            this.outingFlags = {};
            return;
        }
        try {
            const flags = await this.outingPlanService.fetchFlags(codes);
            this.outingFlags = Object.fromEntries(flags);
            this.update();
        } catch (error) {
            console.debug('[GeocacheLogEditorWidget] drapeaux de sortie indisponibles', error);
        }
    }

    /**
     * Réordonne la liste des géocaches selon l'ordre transmis par le tableau.
     * Cet ordre est l'ordre d'envoi des logs, et celui de la numérotation `@cache_count`.
     */
    protected reorderGeocaches(orderedIds: number[]): void {
        const remaining = new Map(this.geocaches.map(gc => [gc.id, gc]));
        const next: GeocacheListItem[] = [];
        for (const id of orderedIds) {
            const gc = remaining.get(id);
            if (gc) {
                next.push(gc);
                remaining.delete(id);
            }
        }
        // Filet de sécurité : une géocache absente de l'ordre transmis garde sa place relative.
        for (const gc of this.geocaches) {
            if (remaining.has(gc.id)) {
                next.push(gc);
            }
        }

        this.geocaches = next;
        this.geocacheIds = next.map(gc => gc.id);
        this.update();
    }

    protected formatFavoritePercent(gc: GeocacheListItem): string {
        return formatFavoritePercentPure(gc);
    }

    protected toggleFavoriteForGeocacheId(geocacheId: number, nextValue: boolean): void {
        const currentValue = this.perCacheFavorite[geocacheId] === true;
        
        if (nextValue && !currentValue) {
            const remaining = this.getRemainingFavoritePoints();
            if (remaining <= 0) {
                this.messages.warn('Plus de PF disponibles');
                return;
            }
        }
        
        this.perCacheFavorite = { ...this.perCacheFavorite, [geocacheId]: nextValue };
        this.update();
    }

    protected getBuiltinPatterns(): LogTextPattern[] {
        return getBuiltinPatterns();
    }

    /**
     * Patterns connus et index de leurs noms.
     *
     * Appelé plusieurs fois par zone de saisie et par frappe (surlignage, compteur,
     * aperçu) : sans mémoïsation il réallouait les patterns intégrés à chaque appel,
     * et le test d'appartenance se faisait par `Array.includes` dans une boucle.
     */
    protected getPatternsIndex(): { all: LogTextPattern[]; names: Set<string> } {
        if (!this.patternsIndexCache || this.patternsIndexCache.source !== this.customPatterns) {
            this.patternsIndexCache = { source: this.customPatterns, ...buildPatternsIndex(this.customPatterns) };
        }
        return this.patternsIndexCache;
    }

    protected getAllPatterns(): LogTextPattern[] {
        return this.getPatternsIndex().all;
    }

    protected async loadPatterns(): Promise<void> {
        this.isLoadingPatterns = true;
        this.update();

        this.customPatterns = await loadCustomPatterns(this.storageService, this.logPatternsStorageKey);

        this.isLoadingPatterns = false;
        this.update();
    }

    protected async savePatterns(): Promise<void> {
        await saveCustomPatterns(this.storageService, this.logPatternsStorageKey, this.customPatterns);
    }

    protected addPattern(name: string, content: string): void {
        const result = createPattern(name, content, () => this.generateId(), this.getAllPatterns());
        if ('error' in result) {
            this.messages.warn(result.error === 'invalid-name'
                ? 'Le nom du pattern est invalide'
                : `Le pattern "@${name.trim().toLowerCase().replace(/[^a-z0-9_]/g, '_')}" existe déjà`);
            return;
        }
        this.customPatterns = addPatternToList(this.customPatterns, result);
        void this.savePatterns();
        this.patternNameInput = '';
        this.patternContentInput = '';
        this.update();
    }

    protected updatePattern(patternId: string, name: string, content: string): void {
        const result = updatePatternInList(this.customPatterns, patternId, name, content, this.getAllPatterns());
        if ('error' in result) {
            this.messages.warn(result.error === 'invalid-name'
                ? 'Le nom du pattern est invalide'
                : `Le pattern "@${name.trim().toLowerCase().replace(/[^a-z0-9_]/g, '_')}" existe déjà`);
            return;
        }
        this.customPatterns = result;
        void this.savePatterns();
        this.editingPattern = null;
        this.patternNameInput = '';
        this.patternContentInput = '';
        this.update();
    }

    protected deletePattern(patternId: string): void {
        this.customPatterns = deletePatternFromList(this.customPatterns, patternId);
        void this.savePatterns();
        this.update();
    }

    protected getCacheCountForIndex(geocacheIndex: number): number {
        return getCacheCountForIndex(geocacheIndex, this.getPatternResolutionContext());
    }

    protected resolvePatternValue(patternName: string, geocacheId: number | null): string {
        return resolvePatternValueCached(patternName, geocacheId, this.getPatternResolutionContext());
    }

    /** Contexte de résolution des @patterns, reconstruit à chaque appel depuis l'état du widget. */
    protected getPatternResolutionContext(): PatternResolutionContext {
        return {
            geocaches: this.geocaches,
            perCacheLogType: this.perCacheLogType,
            logType: this.logType,
            userFindsCount: this.userFindsCount,
            logDate: this.logDate,
            customPatterns: this.customPatterns,
            perCacheVisitTime: this.perCacheVisitTime,
        };
    }

    protected resolveAllPatterns(text: string, geocacheId: number | null): string {
        return resolveAllPatternsCached(text, geocacheId, this.getPatternResolutionContext(), {
            cache: this.patternResolutionCache,
            signature: this.patternResolutionSignature,
        });
    }

    protected getResolvedTextForGeocacheId(geocacheId: number): string {
        const rawText = this.getTextForGeocacheId(geocacheId);
        return this.resolveAllPatterns(rawText, geocacheId);
    }

    /**
     * Longueurs du texte **final** (patterns résolus) pour une zone de saisie.
     *
     * En mode « texte identique » un même texte source donne un texte différent par
     * géocache (`@cache_name`, `@cache_count`…) : on renvoie donc la fourchette
     * observée sur les géocaches qui partiront, et la pire d'entre elles.
     */
    protected getFinalLengthStats(target: 'global' | { geocacheId: number }): {
        raw: number;
        min: number;
        max: number;
        worst?: GeocacheListItem;
    } {
        return computeFinalLengthStatsPure(
            target,
            this.globalText,
            this.perCacheText,
            this.getGeocachesToSubmit(),
            this.geocaches,
            (text, id) => this.resolveAllPatterns(text, id)
        );
    }

    /** Aligne la couche de surlignage sur le défilement du <textarea>. */
    protected syncOverlayScroll(overlayKey: string, textArea: HTMLTextAreaElement): void {
        const overlay = this.overlayElements[overlayKey];
        if (!overlay) {
            return;
        }
        overlay.scrollTop = textArea.scrollTop;
        overlay.scrollLeft = textArea.scrollLeft;
    }

    /** Annule une ouverture d'autocomplétion encore en attente. */
    protected cancelPatternAutocomplete(): void {
        if (this.patternAutocompleteTimer !== undefined) {
            window.clearTimeout(this.patternAutocompleteTimer);
            this.patternAutocompleteTimer = undefined;
        }
    }

    /**
     * Ferme le menu. Ne redessine que s'il était ouvert : sans cette garde, chaque frappe
     * hors d'un @pattern (donc la quasi-totalité) déclenchait un rendu complet inutile.
     */
    protected closePatternAutocomplete(): void {
        this.cancelPatternAutocomplete();
        if (!this.patternAutocompleteOpen) {
            return;
        }
        this.patternAutocompleteOpen = false;
        this.update();
    }

    /** Jeton `@xxx` en cours de saisie devant le curseur, s'il y en a un. */
    protected findPatternTokenAtCaret(value: string, caret: number): { start: number; fragment: string } | undefined {
        return findPatternTokenAtCaretPure(value, caret);
    }

    /**
     * Autocomplétion des @patterns, appelée à chaque frappe.
     *
     * Le positionnement du menu passe par `getCaretCoordinates`, qui crée puis détruit un
     * div-miroir dans le document et force un reflow : bien trop cher pour chaque caractère
     * saisi. On ne garde donc ici que l'analyse du jeton (immédiate, sans DOM) et on diffère
     * l'ouverture proprement dite.
     */
    protected refreshPatternAutocomplete(value: string, textArea: HTMLTextAreaElement, geocacheId: number | null): void {
        const caret = textArea.selectionStart ?? value.length;
        if (!this.findPatternTokenAtCaret(value, caret)) {
            this.closePatternAutocomplete();
            return;
        }

        this.cancelPatternAutocomplete();
        this.patternAutocompleteTimer = window.setTimeout(() => {
            this.patternAutocompleteTimer = undefined;
            if (this.isDisposed) {
                return;
            }
            this.openPatternAutocomplete(textArea, geocacheId);
        }, PATTERN_AUTOCOMPLETE_DELAY_MS);
    }

    /**
     * Ouverture différée du menu. Le texte et le curseur ont pu bouger depuis la frappe qui
     * a armé le timer : on repart de l'état réel du champ de saisie.
     */
    protected openPatternAutocomplete(textArea: HTMLTextAreaElement, geocacheId: number | null): void {
        if (!textArea.isConnected) {
            this.closePatternAutocomplete();
            return;
        }

        const value = textArea.value;
        const caret = textArea.selectionStart ?? value.length;
        const token = this.findPatternTokenAtCaret(value, caret);
        if (!token) {
            this.closePatternAutocomplete();
            return;
        }

        const prefix = token.fragment.toLowerCase();
        const suggestions = buildPatternSuggestions(
            this.getAllPatterns(),
            prefix,
            (name, id) => this.resolvePatternValue(name, id),
            geocacheId
        );

        if (suggestions.length === 0) {
            this.closePatternAutocomplete();
            return;
        }

        this.patternAutocompletePosition = getAutocompletePosition(textArea, token.start);
        this.patternAutocompleteReplaceRange = { start: token.start, end: caret };
        this.patternAutocompleteSuggestions = suggestions;
        this.patternAutocompleteActiveIndex = 0;
        this.patternAutocompleteTargetGeocacheId = geocacheId;
        this.patternAutocompleteOpen = true;
        this.update();
    }

    protected applyPatternSuggestion(suggestion: PatternSuggestion): void {
        const range = this.patternAutocompleteReplaceRange;
        if (!range) {
            return;
        }

        const geocacheId = this.patternAutocompleteTargetGeocacheId;
        this.cancelPatternAutocomplete();

        // Dès l'insertion de @cache_count : on va chercher le vrai nombre de
        // trouvailles pour que l'aperçu affiche le numéro qui sera réellement envoyé.
        if (suggestion.insertText === '@cache_count') {
            void this.refreshUserFindsCount();
        }

        if (geocacheId === null) {
            const result = applySuggestionToText(this.globalText, range, suggestion.insertText);
            this.globalText = result.text;
            this.patternAutocompleteOpen = false;
            this.update();
            requestAnimationFrame(() => {
                if (this.globalTextArea) {
                    this.globalTextArea.focus();
                    this.globalTextArea.setSelectionRange(result.cursorPos, result.cursorPos);
                }
            });
        } else {
            const current = this.perCacheText[geocacheId] ?? '';
            const result = applySuggestionToText(current, range, suggestion.insertText);
            this.perCacheText = { ...this.perCacheText, [geocacheId]: result.text };
            this.patternAutocompleteOpen = false;
            this.update();
            requestAnimationFrame(() => {
                const textArea = this.perCacheTextAreas[geocacheId];
                if (textArea) {
                    textArea.focus();
                    textArea.setSelectionRange(result.cursorPos, result.cursorPos);
                }
            });
        }
    }

    protected handleTextAreaKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>, geocacheId: number | null): void {
        if (!this.patternAutocompleteOpen) {
            return;
        }

        if (e.key === 'ArrowDown') {
            e.preventDefault();
            this.patternAutocompleteActiveIndex = Math.min(
                this.patternAutocompleteActiveIndex + 1,
                this.patternAutocompleteSuggestions.length - 1
            );
            this.update();
        } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            this.patternAutocompleteActiveIndex = Math.max(this.patternAutocompleteActiveIndex - 1, 0);
            this.update();
        } else if (e.key === 'Enter' || e.key === 'Tab') {
            const suggestion = this.patternAutocompleteSuggestions[this.patternAutocompleteActiveIndex];
            if (suggestion) {
                e.preventDefault();
                this.applyPatternSuggestion(suggestion);
            }
        } else if (e.key === 'Escape') {
            e.preventDefault();
            this.closePatternAutocomplete();
        }
    }

    protected handleTextAreaBlur(): void {
        // Une ouverture différée ne doit pas ressusciter le menu après la perte du focus.
        this.cancelPatternAutocomplete();
        window.setTimeout(() => {
            if (!this.isDisposed) {
                this.closePatternAutocomplete();
            }
        }, 150);
    }

    protected getGeocacheById(geocacheId: number): GeocacheListItem | undefined {
        return this.geocaches.find(gc => gc.id === geocacheId);
    }

    protected isGeocacheAlreadyFound(geocacheId: number): boolean {
        return this.getGeocacheById(geocacheId)?.already_found === true;
    }

    /** Trouvée avant cette session (par opposition à "loguée à l'instant", qui a son propre affichage). */
    protected isPendingAlreadyFound(geocacheId: number): boolean {
        return this.isGeocacheAlreadyFound(geocacheId) && !this.isGeocacheSubmittedOk(geocacheId);
    }

    /** Sera loguée "Didn't find it" : c'est l'état signalé en bleu dans le tableau et dans les blocs. */
    protected isPendingDnf(geocacheId: number): boolean {
        return isPendingDnfPure(
            this.getGeocacheById(geocacheId),
            this.getLogTypeForGeocacheId(geocacheId),
            this.perCacheSubmitStatus
        );
    }

    /** Caches trouvées avant cette session et pas encore soumises : les seules à signaler comme "déjà trouvées". */
    protected getPendingAlreadyFoundGeocaches(): GeocacheListItem[] {
        return this.geocaches.filter(gc => gc.already_found === true && !this.isGeocacheSubmittedOk(gc.id));
    }

    protected setGlobalLogType(nextValue: LogTypeValue): void {
        this.logType = nextValue;
        const nextTypes: Record<number, LogTypeValue> = { ...this.perCacheLogType };
        for (const gc of this.geocaches) {
            nextTypes[gc.id] = sanitizeLogTypeForGeocache(nextValue, gc);
        }
        this.perCacheLogType = nextTypes;

        const skipped = this.getPendingAlreadyFoundGeocaches();
        if (nextValue === 'found' && skipped.length > 0) {
            this.messages.warn(
                `${skipped.length} géocache(s) déjà trouvée(s) restent en "Ne pas loguer" : ${skipped.map(gc => gc.gc_code).join(', ')}`
            );
        }
        this.update();
    }

    protected setLogTypeForGeocacheId(geocacheId: number, nextValue: LogTypeValue): void {
        if (nextValue === 'found' && this.isGeocacheAlreadyFound(geocacheId)) {
            const gc = this.getGeocacheById(geocacheId);
            this.messages.warn(`${gc?.gc_code ?? 'Cette géocache'} est déjà loguée "Found it" : impossible de la loguer une seconde fois.`);
            this.update();
            return;
        }

        const nextTypes: Record<number, LogTypeValue> = { ...this.perCacheLogType, [geocacheId]: nextValue };
        this.perCacheLogType = nextTypes;
        this.confirmLogType(geocacheId);

        // Les caches déjà trouvées ne peuvent pas suivre un "Found it" global : on les exclut de l'alignement.
        const values = this.geocaches
            .filter(gc => gc.already_found !== true)
            .map(gc => nextTypes[gc.id] ?? this.logType);
        if (values.length > 0 && values.every(v => v === values[0])) {
            this.logType = values[0];
        }
        this.update();
    }

    /**
     * Rappels du tableau, liés une fois pour toutes : une fonction fléchée recréée à chaque
     * rendu casserait la comparaison superficielle de `React.memo` sur le tableau.
     */
    protected readonly handleTableToggleFavorite = (geocacheId: number, nextValue: boolean): void => {
        this.toggleFavoriteForGeocacheId(geocacheId, nextValue);
    };

    protected readonly handleTableToggleLogType = (geocacheId: number, nextValue: LogTypeValue): void => {
        this.setLogTypeForGeocacheId(geocacheId, nextValue);
    };

    protected readonly handleTableReorder = (orderedGeocacheIds: number[]): void => {
        this.reorderGeocaches(orderedGeocacheIds);
    };

    protected getLogTypeForGeocacheId(geocacheId: number): LogTypeValue {
        const value = this.perCacheLogType[geocacheId] ?? this.logType;
        return sanitizeLogTypeForGeocache(value, this.getGeocacheById(geocacheId));
    }

    protected isGeocacheSubmittedOk(geocacheId: number): boolean {
        return this.perCacheSubmitStatus[geocacheId] === 'ok';
    }

    /** Marquée "Ne pas loguer" : elle reste dans la liste et dans les textes, mais ne part pas à l'envoi. */
    protected isGeocacheSkipped(geocacheId: number): boolean {
        return this.getLogTypeForGeocacheId(geocacheId) === 'skip';
    }

    /**
     * Les seules géocaches qui partiront : ni déjà envoyées, ni marquées "Ne pas
     * loguer", ni au résultat incertain — ces dernières ont pu créer leur log et
     * ne repartent que sur décision explicite (« Pas parti, renvoyer »).
     */
    protected getGeocachesToSubmit(): GeocacheListItem[] {
        return this.geocaches.filter(gc =>
            !this.isGeocacheSubmittedOk(gc.id)
            && !this.isGeocacheSkipped(gc.id)
            && this.perCacheSubmitStatus[gc.id] !== 'uncertain'
        );
    }

    /** Des logs au résultat incertain attendent une vérification sur Geocaching.com. */
    protected hasUncertainSubmissions(): boolean {
        return Object.values(this.perCacheSubmitStatus).some(status => status === 'uncertain');
    }

    /**
     * « Pas parti, renvoyer » : l'utilisateur a vérifié sur la page de la cache que
     * le log n'existe pas — la géocache redevient envoyable au prochain lot.
     * À n'utiliser qu'après vérification : si le log existait, ce serait un doublon.
     */
    protected readonly handleRetryUncertainSubmission = (geocacheId: number): void => {
        if (this.perCacheSubmitStatus[geocacheId] !== 'uncertain') {
            return;
        }
        const next = { ...this.perCacheSubmitStatus };
        delete next[geocacheId];
        this.perCacheSubmitStatus = next;
        this.perCacheSubmitError = { ...this.perCacheSubmitError, [geocacheId]: undefined };
        this.update();
    };

    protected getTextForGeocacheId(geocacheId: number): string {
        return this.useSameTextForAll ? this.globalText : (this.perCacheText[geocacheId] ?? '');
    }

    /**
     * Récapitulatif avant envoi. Les logs postés sur Geocaching.com ne sont plus
     * rattrapables depuis l'app, et la date comme le type de log sont globaux :
     * c'est le dernier point où l'on peut encore repérer qu'ils n'ont pas été vérifiés.
     */
    protected buildSubmissionSummaryNode(toSubmit: GeocacheListItem[]): HTMLElement {
        return buildSubmissionSummaryNodePure(toSubmit, {
            logDate: this.logDate,
            useSameTextForAll: this.useSameTextForAll,
            geocaches: this.geocaches,
            perCacheFavorite: this.perCacheFavorite,
            globalImagesCount: this.globalImages.length,
            getLogTypeForGeocacheId: id => this.getLogTypeForGeocacheId(id),
            getImagesForGeocacheId: id => this.getImagesForGeocacheId(id).length,
            isGeocacheSkipped: id => this.isGeocacheSkipped(id),
            isGeocacheSubmittedOk: id => this.isGeocacheSubmittedOk(id),
            trackableLines: this.getTrackableSummaryLines(toSubmit),
        });
    }

    /**
     * Récapitulatif de confirmation : `trackableLines` vient de l'instantané figé
     * (jamais recalculé sur l'état courant), ce qui garantit que le contenu
     * accepté est exactement celui qui partira.
     */
    protected async confirmSubmission(
        toSubmit: GeocacheListItem[],
        trackableLines: readonly { text: string; highlight: boolean }[]
    ): Promise<boolean> {
        return confirmSubmissionPure(toSubmit, {
            logDate: this.logDate,
            useSameTextForAll: this.useSameTextForAll,
            geocaches: this.geocaches,
            perCacheFavorite: this.perCacheFavorite,
            globalImagesCount: this.globalImages.length,
            getLogTypeForGeocacheId: id => this.getLogTypeForGeocacheId(id),
            getImagesForGeocacheId: id => this.getImagesForGeocacheId(id).length,
            isGeocacheSkipped: id => this.isGeocacheSkipped(id),
            isGeocacheSubmittedOk: id => this.isGeocacheSubmittedOk(id),
            isGeocacheUncertain: id => this.perCacheSubmitStatus[id] === 'uncertain',
            trackableLines: [...trackableLines],
            problemLine: describePendingProblems(this.geocaches, this.perCacheProblem, this.perCacheProblemStatus),
        });
    }

    protected isTrackableAutoVisit(): boolean {
        return this.preferenceService.get<boolean>(TRACKABLE_AUTO_VISIT_PREF, false) === true;
    }

    /** Le lot tel que l'envoi le verra : ordre d'envoi, types de log, géocaches qui partent. */
    protected getTrackableBatchContext(): TrackableBatchContext {
        return {
            geocaches: this.geocaches,
            getLogType: id => this.getLogTypeForGeocacheId(id),
            willSubmit: id => !this.isGeocacheSubmittedOk(id) && !this.isGeocacheSkipped(id),
        };
    }

    protected getTrackablesForGeocache(geocacheId: number): TrackablePayloadEntry[] {
        return trackablesForGeocache(geocacheId, this.trackableInventory, this.trackableSelection, this.getTrackableBatchContext());
    }

    /**
     * Choix de TB à garder dans le brouillon : **overrides seulement** — les actions
     * qui diffèrent du défaut courant, plus les cibles de dépôt explicites. À la
     * restauration les défauts sont recalculés puis les overrides appliqués : une
     * préférence ou une « dernière action » changée entre-temps n'est pas figée.
     * Tant que l'inventaire n'est pas chargé (backend lent ou injoignable), on garde
     * ceux restaurés plutôt que de les perdre à la première sauvegarde.
     */
    protected getTrackableSelectionForDraft(): TrackableSelection | undefined {
        if (this.trackableInventory.length === 0) {
            return Object.keys(this.trackableSelection.actions).length > 0 ? this.trackableSelection : undefined;
        }
        const overrides = trackableSelectionOverrides(
            this.trackableInventory, this.trackableSelection, this.isTrackableAutoVisit()
        );
        return Object.keys(overrides.actions).length > 0 ? overrides : undefined;
    }

    protected getTrackableSummaryLines(toSubmit: GeocacheListItem[]): { text: string; highlight: boolean }[] {
        const summary = summarizeTrackableSelection(this.trackableInventory, this.trackableSelection, this.getTrackableBatchContext());
        const carrying = toSubmit.filter(gc => canCarryTrackables(this.getLogTypeForGeocacheId(gc.id))).length;
        return buildTrackableSummaryLines(summary, carrying);
    }

    /**
     * Charge mon inventaire :
     * - `local` : la copie du backend telle quelle (après un envoi, qu'il vient de mettre à jour) ;
     * - `auto` : relue sur Geocaching.com si elle a plus de 15 minutes (ouverture de l'éditeur) ;
     * - `refresh` : relue sur Geocaching.com, à la demande, avec un bilan affiché.
     */
    protected async loadTrackableInventory(mode: 'local' | 'auto' | 'refresh' = 'local'): Promise<void> {
        if (this.isLoadingTrackables) {
            return;
        }
        this.isLoadingTrackables = true;
        this.trackablesError = undefined;
        this.trackablesNotice = undefined;
        this.update();
        const query = mode === 'refresh'
            ? '?refresh=1'
            : mode === 'auto' ? `?max_age=${TRACKABLE_INVENTORY_MAX_AGE_SECONDS}` : '';
        try {
            const res = await fetch(`${this.getBackendBaseUrl()}/api/trackables/inventory${query}`, {
                credentials: 'include',
            });
            const body = await res.json().catch(() => undefined);
            if (!res.ok || !body?.success) {
                this.trackablesError = res.status === 401
                    ? 'Connectez-vous à Geocaching.com pour charger vos trackables.'
                    : `Inventaire des trackables indisponible${body?.error_message ? ` : ${body.error_message}` : ''}.`;
                return;
            }
            const inventory: InventoryTrackable[] = Array.isArray(body.trackables)
                ? body.trackables.filter((tb: unknown): tb is InventoryTrackable =>
                    !!tb && typeof (tb as InventoryTrackable).reference_code === 'string')
                : [];
            if (this.isSubmitting || this.isConfirmingSubmit) {
                // Le plan de dépôts est figé pour le lot en cours : appliquer un
                // nouvel inventaire maintenant recalculerait la sélection sous ses
                // pieds. Le relevé est gardé en attente, appliqué à la fin.
                this.pendingTrackableInventory = {
                    inventory,
                    lastSyncAt: typeof body.last_sync_at === 'string' ? body.last_sync_at : null,
                };
                this.trackablesNotice =
                    'Nouvel inventaire reçu pendant l’envoi : il sera appliqué à la fin du lot.';
            } else {
                this.applyTrackableInventory(inventory, body);
            }
            if (mode === 'refresh') {
                this.messages.info(describeInventorySync(body.sync));
            }
        } catch (e) {
            console.error('[GeocacheLogEditorWidget] loadTrackableInventory error', e);
            this.trackablesError = 'Backend injoignable : inventaire des trackables non chargé.';
        } finally {
            this.isLoadingTrackables = false;
            this.update();
        }
    }

    /** Applique un relevé d'inventaire : fusion des choix conservés et notices de synchro. */
    protected applyTrackableInventory(inventory: InventoryTrackable[], body: {
        last_sync_at?: unknown;
        empty_remote_guarded?: unknown;
        sync_error?: unknown;
    }): void {
        const codes = new Set(inventory.map(tb => tb.reference_code));
        const dropTargets: Record<string, number> = {};
        for (const [code, target] of Object.entries(this.trackableSelection.dropTargets)) {
            if (codes.has(code)) {
                dropTargets[code] = target;
            }
        }
        this.trackableInventory = inventory;
        this.trackablesLastSyncAt = typeof body.last_sync_at === 'string' ? body.last_sync_at : null;
        this.trackableSelection = {
            actions: withDefaultActions(inventory, this.trackableSelection.actions, this.isTrackableAutoVisit()),
            dropTargets,
        };
        this.trackablesRevision += 1;
        if (body.empty_remote_guarded === true) {
            // Le site a renvoyé un relevé vide alors que la copie locale ne l'était pas :
            // troncation probable — la liste locale est conservée, « Rafraîchir » confirme.
            this.trackablesNotice =
                'Geocaching.com renvoie un inventaire vide : la liste locale est conservée. '
                + 'Si votre inventaire est réellement vide, cliquez « Rafraîchir » pour confirmer.';
        } else if (typeof body.sync_error === 'string' && body.sync_error) {
            this.trackablesNotice = `Relecture sur Geocaching.com impossible (${body.sync_error}) : liste locale affichée.`;
        }
    }

    /** Relecture arrivée pendant confirmation/envoi : appliquée une fois le plan du lot terminé. */
    protected flushPendingTrackableInventory(): void {
        const pending = this.pendingTrackableInventory;
        if (!pending || this.isSubmitting || this.isConfirmingSubmit) {
            return;
        }
        this.pendingTrackableInventory = undefined;
        this.applyTrackableInventory(pending.inventory, { last_sync_at: pending.lastSyncAt });
        this.trackablesNotice = 'Inventaire reçu pendant l’envoi appliqué.';
        this.update();
    }

    protected setTrackableAction(code: string, action: TrackableAction): void {
        this.trackableSelection = {
            ...this.trackableSelection,
            actions: { ...this.trackableSelection.actions, [code]: action },
        };
        this.trackablesRevision += 1;
        // Un choix individuel qui suit une action de masse serait écrasé par
        // « Annuler » : la proposition d'annulation ne vaut plus.
        this.trackablesBulkUndo = undefined;
        // Un « Déposé » choisi à nouveau efface le résultat d'un envoi précédent :
        // l'utilisateur redemande explicitement le dépôt après vérification.
        if (action === 'drop' && code in this.trackableDropResults) {
            const next = { ...this.trackableDropResults };
            delete next[code];
            this.trackableDropResults = next;
        }
        this.update();
    }

    protected setTrackableActions(action: TrackableAction, codes: string[]): void {
        const previous: Record<string, TrackableAction | undefined> = {};
        const actions = { ...this.trackableSelection.actions };
        for (const code of codes) {
            previous[code] = this.trackableSelection.actions[code];
            actions[code] = action;
        }
        this.trackableSelection = { ...this.trackableSelection, actions };
        this.trackablesRevision += 1;
        this.trackablesBulkUndo = codes.length > 0
            ? { count: codes.length, action, previous }
            : undefined;
        // Même règle que setTrackableAction : un « Déposé » collectif redemande
        // explicitement le dépôt — le résultat précédent est effacé.
        if (action === 'drop') {
            const next = { ...this.trackableDropResults };
            for (const code of codes) {
                delete next[code];
            }
            this.trackableDropResults = next;
        }
        this.update();
    }

    /** Annule la dernière action de masse : chaque ligne reprend son choix précédent. */
    protected undoTrackableBulk(): void {
        const undo = this.trackablesBulkUndo;
        if (!undo) {
            return;
        }
        this.trackablesBulkUndo = undefined;
        const actions = { ...this.trackableSelection.actions };
        for (const [code, prev] of Object.entries(undo.previous)) {
            if (prev === undefined) {
                delete actions[code];
            } else {
                actions[code] = prev;
            }
        }
        this.trackableSelection = { ...this.trackableSelection, actions };
        this.trackablesRevision += 1;
        this.update();
    }

    protected setTrackableDropTarget(code: string, geocacheId: number): void {
        this.trackableSelection = {
            ...this.trackableSelection,
            dropTargets: { ...this.trackableSelection.dropTargets, [code]: geocacheId },
        };
        this.trackablesRevision += 1;
        this.update();
    }

    protected renderTrackablesSection(disabled: boolean): React.ReactNode {
        const ctx = this.getTrackableBatchContext();
        const selection = this.trackableSelection;
        const dropTargets: Record<string, number | undefined> = {};
        for (const tb of this.trackableInventory) {
            if (selection.actions[tb.reference_code] === 'drop') {
                dropTargets[tb.reference_code] = resolveDropTarget(tb.reference_code, selection, ctx);
            }
        }
        return (
            <TrackablesSection
                inventory={this.trackableInventory}
                actions={selection.actions}
                dropTargets={dropTargets}
                dropResults={this.trackableDropResults}
                dropCandidates={dropTargetCandidates(ctx)}
                summary={summarizeTrackableSelection(this.trackableInventory, selection, ctx)}
                isOpen={this.isTrackablesOpen}
                isLoading={this.isLoadingTrackables}
                error={this.trackablesError}
                notice={this.trackablesNotice}
                lastSyncAt={this.trackablesLastSyncAt}
                filter={this.trackablesFilter}
                filterClauses={this.trackablesFilterClauses}
                quickFilter={this.trackablesQuickFilter}
                bulkChange={this.trackablesBulkUndo
                    ? { count: this.trackablesBulkUndo.count, action: this.trackablesBulkUndo.action }
                    : undefined}
                disabled={disabled}
                onToggleOpen={() => { this.isTrackablesOpen = !this.isTrackablesOpen; this.update(); }}
                onFilterChange={value => { this.trackablesFilter = value; this.update(); }}
                onFilterClausesChange={clauses => { this.trackablesFilterClauses = clauses; this.update(); }}
                onQuickFilterChange={value => { this.trackablesQuickFilter = value; this.update(); }}
                onActionChange={(code, action) => this.setTrackableAction(code, action)}
                onSetAll={(action, codes) => this.setTrackableActions(action, codes)}
                onUndoBulk={() => this.undoTrackableBulk()}
                onDropTargetChange={(code, id) => this.setTrackableDropTarget(code, id)}
                onRefresh={() => { void this.loadTrackableInventory('refresh'); }}
            />
        );
    }

    /**
     * « Trackables dans cette cache » du lot 4 : relevé des TBs annoncés dans
     * une cache du lot, avec les actions autonomes « Retirer » / « Découvrir »
     * du widget Trackables — jamais mélangées au champ `trackables` du log de
     * cache (les actions visité/déposé restent dans la section ci-dessus).
     */
    protected renderCacheTrackablesBlock(): React.ReactNode {
        const gcCodes = this.geocaches.filter(gc => !!gc.gc_code);
        if (gcCodes.length === 0) {
            return undefined;
        }
        const selected = gcCodes.some(gc => gc.gc_code === this.cacheTrackablesGcCode)
            ? this.cacheTrackablesGcCode!
            : gcCodes[0].gc_code!;
        return (
            <div className='geoapp-log-cache-trackables'>
                <label className='geoapp-log-cache-trackables__picker'>
                    Trackables présents dans
                    <select
                        className='theia-select'
                        value={selected}
                        aria-label='Choisir la cache dont afficher les trackables'
                        onChange={e => { this.cacheTrackablesGcCode = e.currentTarget.value; this.update(); }}
                    >
                        {gcCodes.map(gc => (
                            <option key={gc.gc_code} value={gc.gc_code}>
                                {gc.gc_code} — {gc.name}
                            </option>
                        ))}
                    </select>
                </label>
                <GeocacheTrackablesSection
                    key={selected}
                    gcCode={selected}
                    apiBaseUrl={this.getBackendBaseUrl()}
                    collapsed={this.cacheTrackablesCollapsed}
                    onSectionCollapsedChange={(_sectionId, collapsed) => {
                        this.cacheTrackablesCollapsed = collapsed;
                        this.update();
                    }}
                />
            </div>
        );
    }

    protected async submitLogsToGeocaching(): Promise<void> {
        if (this.isSubmitting || this.isConfirmingSubmit) {
            return;
        }
        if (this.isLoading || this.geocaches.length === 0) {
            this.messages.warn('Aucune géocache à loguer.');
            return;
        }

        const toSubmit = this.getGeocachesToSubmit();
        if (toSubmit.length === 0 && this.getProblemsToSend().length === 0) {
            // Message au plus juste : un lot entièrement incertain n'a rien à voir
            // avec du « Ne pas loguer » — la vérification attend l'utilisateur.
            this.messages.warn(this.hasUncertainSubmissions()
                ? 'Aucune géocache à envoyer : vérifiez d\'abord les logs au résultat incertain sur Geocaching.com, puis « Pas parti, renvoyer » le cas échéant.'
                : 'Aucune géocache à envoyer : les géocaches restantes sont en "Ne pas loguer".');
            return;
        }

        const toConfirm = this.geocaches.filter(gc => this.pendingTypeConfirmation[gc.id] && !this.isGeocacheSubmittedOk(gc.id));
        if (toConfirm.length > 0) {
            this.messages.warn(`Type de log à confirmer pour ${toConfirm.map(gc => gc.gc_code).join(', ')} : `
                + 'le GPS a noté « Needs Maintenance » sans « Found it ». Vérifie le type, puis « C\'est bien ça » dans la section des signalements.');
            return;
        }

        const problemIssues = validateProblemReports(
            this.geocaches, this.perCacheProblem, this.perCacheProblemStatus, id => this.getLogTypeForGeocacheId(id)
        );
        if (problemIssues.length > 0) {
            this.messages.warn(problemIssues.map(issue => issue.message).join(' '));
            return;
        }

        const validation = validateSubmissionTexts(
            toSubmit,
            id => this.getTextForGeocacheId(id),
            id => this.getResolvedTextForGeocacheId(id)
        );

        if (validation.missingText.length > 0) {
            this.messages.warn(buildMissingTextWarning(validation.missingText.length, this.useSameTextForAll));
            return;
        }

        if (validation.tooLong.length > 0) {
            this.messages.warn(buildTooLongTextWarning(validation.tooLong, this.useSameTextForAll));
            return;
        }

        const trackableIssues = validateTrackableSelection(
            this.trackableInventory,
            this.trackableSelection,
            this.getTrackableBatchContext()
        );
        if (trackableIssues.length > 0) {
            this.messages.warn(trackableIssues.map(issue => issue.message).join(' '));
            this.isTrackablesOpen = true;
            this.update();
            return;
        }

        // Instantané figé AVANT la confirmation : le récapitulatif accepté et le
        // plan envoyé consomment exactement les mêmes données gelées. Toute
        // mutation TB (choix, relevé mis en attente) pendant le dialogue change
        // `trackablesRevision` → on re-fige et on redemande.
        let trackableSnapshot = buildTrackableSubmitSnapshot(
            toSubmit, this.trackableInventory, this.trackableSelection,
            this.getTrackableBatchContext(), this.trackablesRevision
        );
        for (;;) {
            this.isConfirmingSubmit = true;
            let confirmed = false;
            try {
                confirmed = await this.confirmSubmission(toSubmit, trackableSnapshot.summaryLines);
            } finally {
                this.isConfirmingSubmit = false;
            }
            if (!confirmed) {
                // Un relevé arrivé pendant la confirmation reprend son cours normal.
                this.flushPendingTrackableInventory();
                return;
            }
            if (this.trackablesRevision === trackableSnapshot.revision && !this.pendingTrackableInventory) {
                break;
            }
            // Le contenu a bougé pendant la confirmation : le récapitulatif
            // accepté ne correspond plus à l'état courant — on re-fige et on
            // demande une nouvelle acceptation.
            this.flushPendingTrackableInventory();
            this.messages.warn(
                'Les trackables ont changé pendant la confirmation : '
                + 'vérifiez le nouveau récapitulatif avant de confirmer à nouveau.'
            );
            trackableSnapshot = buildTrackableSubmitSnapshot(
                toSubmit, this.trackableInventory, this.trackableSelection,
                this.getTrackableBatchContext(), this.trackablesRevision
            );
        }

        this.isSubmitting = true;
        this.lastSubmitSummary = undefined;
        this.stopRequested = false;
        this.submitProgress = undefined;
        this.update();

        // `@cache_count` numérote à partir du nombre de trouvailles du profil :
        // on le resynchronise juste avant l'envoi pour ne pas partir d'une valeur
        // périmée (logs faits ailleurs, onglet ouvert depuis longtemps…).
        if (this.usesCacheCountPattern()) {
            await this.refreshUserFindsCount();
        }

        let ok = 0;
        let failed = 0;
        /** Résultats incertains : le log a pu être créé — jamais renvoyés à l'aveugle. */
        let uncertain = 0;
        let processed = 0;
        /** Signalements : partis, en échec, à vérifier. */
        const problemCounts = { ok: 0, failed: 0, uncertain: 0 };
        /** "Envoyer sans les photos" appliqué au reste du lot : on ne redemande plus. */
        let sendWithoutImagesForBatch = false;
        /** Codes GC réellement publiés : récapitulatif de la notification si l'onglet se ferme. */
        const submittedCodes: string[] = [];
        /** Fermeture de l'onglet décidée en fin de lot, exécutée après la remise à zéro de l'état. */
        let closeAfterSubmit = false;
        // Plan des TBs figé avec l'instantané de confirmation : le payload ne peut
        // pas diverger du récapitulatif accepté. Le tracker suit ce qui s'est
        // *réellement* passé — un dépôt dont la cible échoue ne disparaît plus
        // silencieusement des logs suivants.
        const trackablePlan = trackableSnapshot.plan;
        const dropTracker = new TrackableDropTracker(trackablePlan);
        let trackablesSent = false;
        /** Journal : entrées TB parties dans un log qui existe (ou peut exister) côté site. */
        const sentTrackableEntries: Record<number, TrackablePayloadEntry[]> = {};

        try {
            for (const gc of this.geocaches) {
                if (this.isGeocacheSubmittedOk(gc.id) || this.isGeocacheSkipped(gc.id)) {
                    // Log principal déjà parti, ou pas de log principal : reste peut-être un signalement.
                    if (!this.stopRequested && this.isProblemPendingFor(gc.id)) {
                        problemCounts[await this.sendProblemReport(gc)] += 1;
                        this.update();
                    }
                    continue;
                }
                // Arrêt demandé : on ne coupe jamais une géocache en plein vol (photos déjà
                // uploadées, log peut-être posté), on s'arrête entre deux itérations.
                if (this.stopRequested) {
                    break;
                }
                processed += 1;
                this.submitProgress = {
                    current: processed,
                    total: toSubmit.length,
                    gcCode: gc.gc_code,
                    imagesDone: 0,
                    imagesTotal: this.getImagesForGeocacheId(gc.id).length,
                };
                this.update();

                const logTypeForGc = this.getLogTypeForGeocacheId(gc.id);

                const upload = await this.uploadImagesForGeocache(gc.id, (done, total) => {
                    if (this.submitProgress) {
                        this.submitProgress = { ...this.submitProgress, imagesDone: done, imagesTotal: total };
                        this.update();
                    }
                });
                if (upload.failed > 0 && !sendWithoutImagesForBatch) {
                    const decision = await this.askImageFailureDecision(gc, upload);
                    if (decision === 'send-all') {
                        sendWithoutImagesForBatch = true;
                    } else if (decision === 'skip') {
                        failed += 1;
                        this.perCacheSubmitStatus = { ...this.perCacheSubmitStatus, [gc.id]: 'failed' };
                        this.perCacheSubmitError = {
                            ...this.perCacheSubmitError,
                            [gc.id]: `${upload.failed} photo(s) non envoyée(s) : log non soumis`,
                        };
                        this.messages.warn(`${gc.gc_code} - log non envoyé (${upload.failed} photo(s) en échec)`);
                        // Cible sautée : les dépôts prévus ici n'ont pas eu lieu.
                        await this.settleTrackableDrops(dropTracker, gc, toSubmit, 'skipped');
                        this.update();
                        continue;
                    }
                }
                // Entrées ajustées au réel : un dépôt non confirmé sur une cible déjà
                // passée remet le TB « en main » (none) au lieu de le faire disparaître.
                const trackableEntries = dropTracker.effectiveEntries(gc.id);
                const payload = buildLogSubmissionPayload(
                    this.getResolvedTextForGeocacheId(gc.id),
                    this.logDate,
                    logTypeForGc,
                    this.perCacheFavorite[gc.id] === true,
                    upload.guids,
                    trackableEntries,
                    // Un identifiant par cache et par lot : les deux essais de la retry
                    // le partagent (le backend rejoue alors la réponse du premier au
                    // lieu de poster un doublon), un nouveau clic en génère un autre.
                    newSubmitOperationId(gc.gc_code)
                );

                dropTracker.markSubmitted(gc.id);
                const result = await submitOneLog(this.getBackendBaseUrl(), gc.id, payload);
                if (result.ok) {
                    ok += 1;
                    submittedCodes.push(gc.gc_code);
                    if (trackableEntries.some(entry => entry.action !== 'none')) {
                        trackablesSent = true;
                    }
                    sentTrackableEntries[gc.id] = trackableEntries;
                    await this.settleTrackableDrops(dropTracker, gc, toSubmit, 'submitted-ok');
                    this.perCacheSubmitStatus = { ...this.perCacheSubmitStatus, [gc.id]: 'ok' };
                    this.perCacheSubmitReference = { ...this.perCacheSubmitReference, [gc.id]: result.logReferenceCode };
                    this.perCacheSubmitError = { ...this.perCacheSubmitError, [gc.id]: undefined };
                    // On ne marque pas `already_found` ici : le statut 'ok' verrouille déjà la ligne
                    // et affiche "loguée" plutôt que "déjà trouvée", qui serait trompeur juste après l'envoi.

                    if (typeof window !== 'undefined') {
                        window.dispatchEvent(new CustomEvent('geoapp-geocache-log-submitted', {
                            detail: {
                                geocacheId: gc.id,
                                gcCode: gc.gc_code,
                                logType: logTypeForGc,
                                logDate: this.logDate,
                                found: logTypeForGc === 'found',
                                logReferenceCode: result.logReferenceCode,
                            }
                        }));
                    }
                    // Le backend a déjà persisté found/found_date/logs_count : on signale
                    // le changement pour que la fiche détails, la table de la zone, la
                    // carte et l'arbre se rafraîchissent sans attendre une réouverture.
                    this.widgetEventsService.notifyGeocacheChanged({
                        geocacheId: gc.id,
                        reason: 'log-submitted',
                        source: 'log-editor',
                    });
                } else if (result.alreadyLogged) {
                    this.perCacheSubmitStatus = { ...this.perCacheSubmitStatus, [gc.id]: 'skipped' };
                    // Le backend confirme qu'un log du même type existe déjà sur GC.
                    // Pour "Found it" : on marque la cache comme trouvée (found_date fournie).
                    // Pour notes/DNF : on ne marque PAS already_found — la cache n'est pas
                    // "trouvée" pour autant, elle a juste un log existant (potentiellement
                    // créé par le retry après un timeout).
                    if (result.alreadyLoggedLogType === 'found' || result.foundDate) {
                        this.geocaches = this.geocaches.map(item => item.id === gc.id
                            ? { ...item, already_found: true, found_date: result.foundDate ?? item.found_date }
                            : item);
                    }
                    this.perCacheLogType = { ...this.perCacheLogType, [gc.id]: 'skip' };
                    const logTypeLabel = result.alreadyLoggedLogType === 'dnf'
                        ? 'DNF'
                        : result.alreadyLoggedLogType === 'note'
                        ? 'note'
                        : 'Found it';
                    this.messages.warn(`${gc.gc_code} - déjà loguée (${logTypeLabel}, ignorée)`);
                    // Le log existe côté site : les entrées TB envoyées ont pu y figurer.
                    sentTrackableEntries[gc.id] = trackableEntries;
                    // Le log existant a pu être le nôtre (essai coupé) : tranché par l'inventaire distant.
                    await this.settleTrackableDrops(dropTracker, gc, toSubmit, 'alreadyLogged');
                } else if (result.ambiguous) {
                    // Le log a pu être créé malgré l'absence de réponse : la cache n'est
                    // PAS en échec — un échec repartirait au prochain « Envoyer » — mais
                    // « incertain », hors de tout renvoi aveugle. L'utilisateur vérifie
                    // sur la page de la cache, puis laisse tel quel ou réarme à la main.
                    uncertain += 1;
                    this.perCacheSubmitStatus = { ...this.perCacheSubmitStatus, [gc.id]: 'uncertain' };
                    this.perCacheSubmitError = { ...this.perCacheSubmitError, [gc.id]: result.error ?? 'Résultat distant incertain' };
                    this.messages.warn(`${gc.gc_code} - résultat incertain : le log a peut-être été créé, vérifiez sur la page de la cache`);
                    sentTrackableEntries[gc.id] = trackableEntries;
                    await this.settleTrackableDrops(dropTracker, gc, toSubmit, 'ambiguous');
                } else {
                    failed += 1;
                    this.perCacheSubmitStatus = { ...this.perCacheSubmitStatus, [gc.id]: 'failed' };
                    this.perCacheSubmitError = { ...this.perCacheSubmitError, [gc.id]: result.error ?? 'Erreur réseau/backend' };
                    this.messages.warn(`${gc.gc_code} - échec${result.error ? ` (${result.error})` : ''}`);
                    await this.settleTrackableDrops(dropTracker, gc, toSubmit, 'failed');
                }

                // Session expirée : rien n'est parti pour cette cache, et toutes les
                // suivantes échoueraient à l'identique. On arrête le lot ici — entre deux
                // caches, comme pour un arrêt demandé — plutôt que de produire 20 échecs
                // génériques : la reconnexion est le seul geste utile.
                if (result.notAuthenticated) {
                    this.messages.warn("Session Geocaching.com expirée : lot interrompu. Reconnectez-vous, puis relancez l'envoi.");
                    break;
                }

                // Comme c:geo : le signalement part après le log principal, et seulement s'il a réussi
                // (ou si Geocaching.com en a déjà un : la cache est alors passée en « Ne pas loguer »).
                if ((this.isGeocacheSubmittedOk(gc.id) || this.isGeocacheSkipped(gc.id)) && this.isProblemPendingFor(gc.id)) {
                    problemCounts[await this.sendProblemReport(gc)] += 1;
                }

                this.update();
            }

            this.lastSubmitSummary = { ok, failed, uncertain };
            const problemSummary = describeProblemOutcome(problemCounts);
            if (problemSummary) {
                if (problemCounts.failed > 0 || problemCounts.uncertain > 0) {
                    this.messages.warn(problemSummary);
                } else {
                    this.messages.info(problemSummary);
                }
            }
            // Bilan des dépôts : déposé / échoué / à vérifier — jamais confondu avec un succès.
            const dropOutcome = dropTracker.outcome();
            const dropLines = buildTrackableDropOutcomeLines(dropOutcome);
            if (dropLines.length > 0) {
                const text = dropLines.map(line => line.text).join('\n');
                if (dropOutcome.failed.length > 0 || dropOutcome.uncertain.length > 0) {
                    this.messages.warn(text);
                } else {
                    this.messages.info(text);
                }
            }
            if (trackablesSent) {
                // Les TBs déposés ont quitté l'inventaire (le backend l'a noté) : on relit sa copie.
                void this.loadTrackableInventory();
            }
            if (ok > 0 || problemCounts.ok > 0) {
                // Journal TB : ce qui est réellement parti, et le sort de chaque dépôt.
                const dropOutcomes: Record<string, 'confirmed' | 'failed' | 'uncertain'> = {};
                for (const drop of dropOutcome.confirmed) {
                    dropOutcomes[drop.code] = 'confirmed';
                }
                for (const drop of dropOutcome.failed) {
                    dropOutcomes[drop.code] = 'failed';
                }
                for (const drop of dropOutcome.uncertain) {
                    dropOutcomes[drop.code] = 'uncertain';
                }
                await this.saveCurrentStateToHistory({ sent: sentTrackableEntries, dropOutcomes });
            }

            if (this.getGeocachesToSubmit().length === 0 && !this.hasProblemsToFollowUp() && !this.hasUncertainSubmissions()) {
                // Tout est parti : le travail vit désormais dans l'historique, le brouillon n'a plus d'objet.
                this.draftAutosaveSuspended = true;
                this.restoredDraftAt = undefined;
                await this.deleteDraft();
            } else {
                // Lot incomplet ou incertain : on fige tout de suite l'état, y compris les logs déjà postés.
                this.flushPendingDraftSave();
                await this.persistDraft();
            }
            const notLogged = this.geocaches.filter(gc => this.isGeocacheSkipped(gc.id)).length;
            closeAfterSubmit = shouldCloseEditorAfterSubmit({
                enabled: this.preferenceService.get<boolean>(CLOSE_EDITOR_AFTER_SUBMIT_PREF, false) === true,
                ok,
                failed,
                uncertain,
                // Un signalement en échec ou à vérifier garde l'onglet ouvert : son statut n'est visible qu'ici.
                remainingToSubmit: this.getGeocachesToSubmit().length + (this.hasProblemsToFollowUp() ? 1 : 0),
            });
            if (closeAfterSubmit) {
                // La page s'en va : cette notification est tout ce qui reste du lot,
                // elle ne s'efface donc pas d'elle-même (`timeout: 0`).
                this.messages.info(
                    buildCloseAfterSubmitMessage({ ok, logDate: this.logDate, gcCodes: submittedCodes, notLoggedCount: notLogged }),
                    { timeout: 0 }
                );
            } else {
                const summary = buildSubmitSummaryMessage(ok, failed, notLogged, uncertain);
                if (summary.isError) {
                    this.messages.warn(summary.text);
                } else {
                    this.messages.info(summary.text);
                }
            }

            const remaining = toSubmit.length - processed;
            if (this.stopRequested && remaining > 0) {
                this.messages.warn(buildStopMessage(remaining));
            }
        } finally {
            this.isSubmitting = false;
            this.stopRequested = false;
            this.submitProgress = undefined;
            // Relevé gardé en attente pendant le lot : appliqué sur l'état final.
            this.flushPendingTrackableInventory();
            this.update();
        }

        // Après le `finally` : l'onglet se ferme sur un état d'envoi propre, brouillon
        // déjà supprimé, et `onCloseRequest` n'a plus rien à écrire.
        if (closeAfterSubmit) {
            this.close();
        }
    }

    /* ---------------------------------------------------------- Signalements */

    protected getDefaultProblemText(category: ProblemCategory): string {
        return defaultProblemText(category, this.preferenceService.get<Record<string, unknown>>(PROBLEM_TEXTS_PREF, {}));
    }

    protected isProblemPendingFor(geocacheId: number): boolean {
        return isProblemPending(this.perCacheProblem[geocacheId], this.perCacheProblemStatus[geocacheId]);
    }

    /** Signalements qui partiront au prochain envoi. */
    protected getProblemsToSend(): GeocacheListItem[] {
        return this.geocaches.filter(gc => this.isProblemPendingFor(gc.id));
    }

    /** Un signalement attend encore quelque chose : envoi, ou vérification d'une issue incertaine. */
    protected hasProblemsToFollowUp(): boolean {
        return this.getProblemsToSend().length > 0
            || Object.values(this.perCacheProblemStatus).some(status => status === 'uncertain');
    }

    /** Un seul essai : un doublon de signalement ne serait pas forcément refusé par Geocaching.com. */
    protected async sendProblemReport(gc: GeocacheListItem): Promise<ProblemSubmitStatus> {
        const report = this.perCacheProblem[gc.id];
        const result = await submitProblemReport(this.getBackendBaseUrl(), gc.id, {
            category: report.category,
            text: report.text.trim(),
            date: this.logDate,
            mainLogType: this.getLogTypeForGeocacheId(gc.id),
        });
        this.perCacheProblemStatus = { ...this.perCacheProblemStatus, [gc.id]: result.status };
        this.perCacheProblemError = { ...this.perCacheProblemError, [gc.id]: result.error };
        if (result.logReferenceCode) {
            this.perCacheProblemReference = { ...this.perCacheProblemReference, [gc.id]: result.logReferenceCode };
        }
        if (result.status !== 'ok') {
            this.messages.warn(`${gc.gc_code} - signalement ${result.status === 'uncertain' ? 'à vérifier' : 'en échec'}${result.error ? ` (${result.error})` : ''}`);
        }
        return result.status;
    }

    protected confirmLogType(geocacheId: number): void {
        if (this.pendingTypeConfirmation[geocacheId]) {
            const next = { ...this.pendingTypeConfirmation };
            delete next[geocacheId];
            this.pendingTypeConfirmation = next;
            this.update();
        }
    }

    protected readonly handleAddProblem = (geocacheId: number): void => {
        const category: ProblemCategory = this.getLogTypeForGeocacheId(geocacheId) === 'dnf' ? 'missing' : 'needsMaintenance';
        this.perCacheProblem = {
            ...this.perCacheProblem,
            [geocacheId]: { category, text: this.getDefaultProblemText(category) },
        };
        this.update();
    };

    protected readonly handleRemoveProblem = (geocacheId: number): void => {
        const next = { ...this.perCacheProblem };
        delete next[geocacheId];
        this.perCacheProblem = next;
        const nextStatus = { ...this.perCacheProblemStatus };
        delete nextStatus[geocacheId];
        this.perCacheProblemStatus = nextStatus;
        this.update();
    };

    protected readonly handleProblemCategory = (geocacheId: number, category: ProblemCategory): void => {
        const current = this.perCacheProblem[geocacheId];
        if (!current) {
            return;
        }
        // Le texte suit la catégorie tant qu'il n'a pas été retouché.
        const untouched = !current.text.trim() || current.text === this.getDefaultProblemText(current.category);
        this.perCacheProblem = {
            ...this.perCacheProblem,
            [geocacheId]: { category, text: untouched ? this.getDefaultProblemText(category) : current.text },
        };
        this.update();
    };

    protected readonly handleProblemText = (geocacheId: number, text: string): void => {
        const current = this.perCacheProblem[geocacheId];
        if (!current) {
            return;
        }
        this.perCacheProblem = { ...this.perCacheProblem, [geocacheId]: { ...current, text } };
        this.update();
    };

    protected readonly handleConfirmLogType = (geocacheId: number): void => {
        this.confirmLogType(geocacheId);
    };

    protected readonly handleRetryUncertainProblem = (geocacheId: number): void => {
        const next = { ...this.perCacheProblemStatus };
        delete next[geocacheId];
        this.perCacheProblemStatus = next;
        this.perCacheProblemError = { ...this.perCacheProblemError, [geocacheId]: undefined };
        this.update();
    };

    protected readonly getLogTypeForProblems = (geocacheId: number): LogTypeValue => this.getLogTypeForGeocacheId(geocacheId);

    protected renderProblemReportsSection(): React.ReactNode {
        return (
            <ProblemReportsSection
                geocaches={this.geocaches}
                reports={this.perCacheProblem}
                status={this.perCacheProblemStatus}
                references={this.perCacheProblemReference}
                errors={this.perCacheProblemError}
                pendingTypeConfirmation={this.pendingTypeConfirmation}
                getLogType={this.getLogTypeForProblems}
                disabled={this.isSubmitting}
                onAdd={this.handleAddProblem}
                onRemove={this.handleRemoveProblem}
                onChangeCategory={this.handleProblemCategory}
                onChangeText={this.handleProblemText}
                onConfirmType={this.handleConfirmLogType}
                onRetryUncertain={this.handleRetryUncertainProblem}
            />
        );
    }

    /** Demande l'arrêt du lot : effectif dès que la géocache en cours est terminée. */
    protected requestSubmitStop(): void {
        if (!this.isSubmitting || this.stopRequested) {
            return;
        }
        this.stopRequested = true;
        this.update();
    }

    protected formatVisitedIso(dateOnly: string): string {
        return formatVisitedIso(dateOnly);
    }

    protected getLogTypeLabel(value: LogTypeValue): string {
        return getLogTypeLabelPure(value);
    }

    protected escapeFieldNotesText(value: string): string {
        return escapeFieldNotesText(value);
    }

    protected buildFieldNotes(): string {
        return buildFieldNotesPure(
            this.geocaches,
            this.logDate,
            this.useSameTextForAll,
            this.globalText,
            this.perCacheText,
            id => this.getLogTypeForGeocacheId(id),
            id => this.isGeocacheSkipped(id)
        );
    }

    protected async copyFieldNotes(): Promise<void> {
        try {
            const content = this.buildFieldNotes();
            if (!content) {
                this.messages.warn('Aucune field note : toutes les géocaches sont en "Ne pas loguer".');
                return;
            }
            await navigator.clipboard.writeText(content);
            this.messages.info('Field notes copiées dans le presse-papiers.');
        } catch (e) {
            console.error('[GeocacheLogEditorWidget] copyFieldNotes error', e);
            this.messages.error('Impossible de copier dans le presse-papiers.');
        }
    }

    protected downloadFieldNotes(): void {
        try {
            const content = this.buildFieldNotes();
            const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = 'geocache_visits.txt';
            document.body.appendChild(a);
            a.click();
            a.remove();
            window.URL.revokeObjectURL(url);
        } catch (e) {
            console.error('[GeocacheLogEditorWidget] downloadFieldNotes error', e);
            this.messages.error('Impossible de télécharger le fichier.');
        }
    }

    /**
     * Lexique géocaching effectif, ou liste vide si l'utilisateur l'a désactivé.
     *
     * Lu à chaque appel IA plutôt que mémorisé : éditer le lexique dans les préférences doit
     * porter sur la traduction suivante, sans rouvrir l'éditeur de logs. `resolveLexicon`
     * mémoïse la fusion, le coût se limite donc à la lecture de la préférence.
     */
    protected getLexicon(): readonly LexiconEntry[] {
        if (this.preferenceService.get<boolean>(this.lexiconEnabledPreferenceKey, true) === false) {
            return [];
        }
        const entries = this.preferenceService.get<LexiconEntry[]>(this.lexiconEntriesPreferenceKey, []);
        return resolveLexicon(Array.isArray(entries) ? entries : []);
    }

    // --- Traduction IA du texte du log ---

    /** Vrai si rien ne s’oppose à une traduction : une langue est configurée et aucun appel n’est en cours. */
    protected canTranslate(): boolean {
        return this.logLanguage.trim() !== '' && this.aiBusyKey === undefined && !this.isSubmitting;
    }

    /** Explication affichée en infobulle quand « Traduire » est désactivé. */
    protected getTranslateDisabledReason(): string | undefined {
        if (this.logLanguage.trim() === '') {
            return 'Aucune langue configurée : Préférences → Logs → Traduction.';
        }
        if (this.aiBusyKey !== undefined) {
            return 'Un appel à l’IA est déjà en cours.';
        }
        return undefined;
    }

    /** Vrai si rien ne s’oppose à une correction. Contrairement à la traduction, aucune langue n’est requise. */
    protected canImprove(): boolean {
        return this.aiBusyKey === undefined && !this.isSubmitting;
    }

    /** Explication affichée en infobulle quand « Corriger » est désactivé. */
    protected getImproveDisabledReason(): string | undefined {
        if (this.aiBusyKey !== undefined) {
            return 'Un appel à l’IA est déjà en cours.';
        }
        return undefined;
    }

    /**
     * Cœur de la traduction : un appel, quel que soit le point d’entrée.
     * Retourne le texte assemblé, ou `undefined` si rien n’est exploitable.
     */
    protected async runTranslation(sourceText: string, subjectId?: string): Promise<string | undefined> {
        const mode: LogTranslationMode =
            this.preferenceService.get<string>(this.translationModePreferenceKey, 'replace') === 'bilingual'
                ? 'bilingual'
                : 'replace';
        const separator = this.preferenceService.get<string>(this.translationSeparatorPreferenceKey, '---') ?? '---';
        const addNotice = this.preferenceService.get<boolean>(this.translationAddNoticePreferenceKey, true) !== false;
        const noticeText = this.preferenceService.get<string>(
            this.translationNoticeTextPreferenceKey,
            DEFAULT_TRANSLATION_NOTICE
        ) ?? DEFAULT_TRANSLATION_NOTICE;

        const result = await translateLogWithAiPure(
            this.aiExecutionService,
            sourceText,
            this.logLanguage,
            this.getPatternsIndex().names,
            mode,
            separator,
            addNotice,
            noticeText,
            this.getLexicon(),
            subjectId
        );

        if (!result) {
            this.messages.warn('L’IA n’a renvoyé aucune traduction.');
            return undefined;
        }

        this.warnAboutLostPatterns(result.lostPatterns);

        if (result.lexiconDeviations.length > 0) {
            // Une consigne de lexique ignorée n'est pas une erreur de syntaxe : le texte reste
            // publiable, et c'est à l'utilisateur de juger si « DNF » devait survivre.
            const shown = result.lexiconDeviations.slice(0, 4)
                .map(({ term, expected }) => term === expected ? `« ${term} »` : `« ${term} » → « ${expected} »`)
                .join(', ');
            const more = result.lexiconDeviations.length > 4 ? ` (+${result.lexiconDeviations.length - 4})` : '';
            this.messages.warn(`Termes du lexique non repris dans la traduction : ${shown}${more}.`);
        }

        return result.text;
    }

    /** Cœur de la correction. Ne dépend d’aucune langue : le mode courant suffit. */
    protected async runImprovement(sourceText: string, subjectId?: string): Promise<string | undefined> {
        const result = await improveLogWithAiPure(
            this.aiExecutionService,
            sourceText,
            this.improvementMode,
            this.getPatternsIndex().names,
            this.getLexicon(),
            subjectId
        );

        if (!result) {
            this.messages.warn('L’IA n’a renvoyé aucun texte.');
            return undefined;
        }

        this.warnAboutLostPatterns(result.lostPatterns);
        return result.text;
    }

    /**
     * Un pattern réécrit ne sera plus résolu : le signaler sans bloquer — le texte est sous les
     * yeux de l’utilisateur, qui peut revenir à l’original.
     */
    protected warnAboutLostPatterns(lostPatterns: string[]): void {
        if (lostPatterns.length === 0) {
            return;
        }
        const lead = lostPatterns.length > 1
            ? 'les patterns suivants ont disparu'
            : 'le pattern suivant a disparu';
        const names = lostPatterns.map(name => `@${name}`).join(', ');
        this.messages.warn(`Texte appliqué, mais ${lead} : ${names}. Vérifiez le texte avant d’envoyer.`);
    }

    /** Description de la tâche « traduire », partagée par ses trois points d’entrée. */
    protected translationJob(): AiRewriteJob {
        return {
            action: 'translate',
            canRun: () => this.canTranslate(),
            verb: 'traduire',
            run: (sourceText, subjectId) => this.runTranslation(sourceText, subjectId),
            successMessage: `Log traduit en ${this.logLanguage}.`,
            lengthSubject: 'La traduction',
            reportError: error => this.reportAiError(error, 'la traduction', 'Traduction de logs'),
            batch: {
                title: 'Traduire tous les blocs',
                ok: 'Traduire',
                confirm: count => `${count} géocache(s) seront traduites en ${this.logLanguage}, `
                    + 'soit autant d’appels au modèle IA. Continuer ?',
                done: count => `${count} bloc(s) traduit(s) en ${this.logLanguage}`,
            },
        };
    }

    /** Description de la tâche « corriger », partagée par ses trois points d’entrée. */
    protected improvementJob(): AiRewriteJob {
        const mode = getLogImprovementMode(this.improvementMode);
        return {
            action: 'improve',
            canRun: () => this.canImprove(),
            verb: 'corriger',
            run: (sourceText, subjectId) => this.runImprovement(sourceText, subjectId),
            successMessage: mode.doneMessage,
            lengthSubject: 'Le texte corrigé',
            reportError: error => this.reportAiError(error, 'la correction', 'Correction de logs'),
            batch: {
                title: mode.label,
                ok: 'Corriger',
                confirm: count => `${count} géocache(s) seront traitées (${mode.label.toLowerCase()}), `
                    + 'soit autant d’appels au modèle IA. Continuer ?',
                done: count => `${count} bloc(s) ${mode.doneParticiple}`,
            },
        };
    }

    /**
     * Applique une tâche IA à une zone, texte commun ou bloc d’une géocache.
     *
     * Mémorise l’original pour le retour en arrière, avertit si la sortie dépasse la limite de
     * Geocaching.com, et relâche le verrou quoi qu’il arrive.
     */
    protected async applyAiRewrite(target: 'global' | { geocacheId: number }, job: AiRewriteJob): Promise<void> {
        if (!job.canRun()) {
            return;
        }

        const isGlobal = target === 'global';
        const sourceText = (isGlobal ? this.globalText : this.perCacheText[target.geocacheId] || '').trim();
        if (!sourceText) {
            const subject = isGlobal ? 'Le texte du log est vide' : 'Le texte de cette géocache est vide';
            this.messages.warn(`${subject} : rien à ${job.verb}.`);
            return;
        }

        this.aiBusyKey = isGlobal ? 'global' : target.geocacheId;
        this.aiBusyAction = job.action;
        this.update();

        try {
            const rewritten = await job.run(
                sourceText,
                getLogAiSubjectId(isGlobal ? 'global' : target.geocacheId)
            );
            if (!rewritten) {
                return;
            }
            this.storeAiRewrite(target, rewritten);
            this.warnIfTooLong(target, job.lengthSubject);
            this.messages.info(job.successMessage);
            this.scheduleDraftSave();
        } catch (error) {
            job.reportError(error);
        } finally {
            this.aiBusyKey = undefined;
            this.aiBusyAction = undefined;
            this.update();
        }
    }

    /** Remplace le texte d’une zone en gardant l’original sous la main pour le retour en arrière. */
    protected storeAiRewrite(target: 'global' | { geocacheId: number }, text: string): void {
        if (target === 'global') {
            this.preAiGlobalText = this.globalText;
            this.globalText = text;
            return;
        }
        this.preAiPerCacheText = {
            ...this.preAiPerCacheText,
            [target.geocacheId]: this.perCacheText[target.geocacheId] ?? '',
        };
        this.perCacheText = { ...this.perCacheText, [target.geocacheId]: text };
    }

    protected translateGlobalText(): Promise<void> {
        return this.applyAiRewrite('global', this.translationJob());
    }

    protected translatePerCacheText(geocacheId: number): Promise<void> {
        return this.applyAiRewrite({ geocacheId }, this.translationJob());
    }

    protected improveGlobalText(): Promise<void> {
        return this.applyAiRewrite('global', this.improvementJob());
    }

    protected improvePerCacheText(geocacheId: number): Promise<void> {
        return this.applyAiRewrite({ geocacheId }, this.improvementJob());
    }

    protected revertGlobalAiEdit(): void {
        if (this.preAiGlobalText === undefined) {
            return;
        }
        this.globalText = this.preAiGlobalText;
        this.preAiGlobalText = undefined;
        this.update();
        this.scheduleDraftSave();
    }

    protected revertPerCacheAiEdit(geocacheId: number): void {
        const original = this.preAiPerCacheText[geocacheId];
        if (original === undefined) {
            return;
        }
        this.perCacheText = { ...this.perCacheText, [geocacheId]: original };
        const rest = { ...this.preAiPerCacheText };
        delete rest[geocacheId];
        this.preAiPerCacheText = rest;
        this.update();
        this.scheduleDraftSave();
    }

    /**
     * Applique une tâche IA à tous les blocs non vides, séquentiellement.
     *
     * C’est le point de la fonctionnalité qui peut coûter cher (un appel LLM par cache) :
     * il est confirmé à l’avance et interruptible.
     */
    protected async runBatchOverPerCacheTexts(job: AiRewriteJob): Promise<void> {
        if (!job.canRun() || this.batchAiProgress !== undefined) {
            return;
        }

        const targets = this.geocaches.filter(gc => {
            if (this.getLogTypeForGeocacheId(gc.id) === 'skip') {
                return false;
            }
            if (this.isGeocacheSubmittedOk(gc.id)) {
                return false;
            }
            return (this.perCacheText[gc.id] || '').trim() !== '';
        });

        if (targets.length === 0) {
            this.messages.warn(`Aucun bloc à ${job.verb} : les zones de texte sont vides.`);
            return;
        }

        const confirmed = await new ConfirmDialog({
            title: job.batch.title,
            msg: job.batch.confirm(targets.length),
            ok: job.batch.ok,
            cancel: 'Annuler',
        }).open();

        if (!confirmed) {
            return;
        }

        this.batchAiStopRequested = false;
        this.batchAiProgress = { current: 0, total: targets.length };
        this.aiBusyAction = job.action;
        this.update();

        let rewrittenCount = 0;
        let failedCount = 0;
        let processedCount = 0;

        try {
            for (const gc of targets) {
                if (this.batchAiStopRequested) {
                    break;
                }

                processedCount += 1;
                this.batchAiProgress = { current: processedCount, total: targets.length };
                this.aiBusyKey = gc.id;
                this.update();

                try {
                    const sourceText = (this.perCacheText[gc.id] || '').trim();
                    if (!sourceText) {
                        continue;
                    }
                    const rewritten = await job.run(sourceText, getLogAiSubjectId(gc.id));
                    if (!rewritten) {
                        failedCount += 1;
                        continue;
                    }
                    this.storeAiRewrite({ geocacheId: gc.id }, rewritten);
                    rewrittenCount += 1;
                } catch (error) {
                    // Une cache qui échoue ne doit pas emporter le lot — sauf l’absence de
                    // modèle, qui ferait échouer toutes les suivantes à l’identique.
                    if (error instanceof NoLanguageModelError) {
                        job.reportError(error);
                        break;
                    }
                    console.error('[GeocacheLogEditorWidget] runBatchOverPerCacheTexts error', error);
                    failedCount += 1;
                } finally {
                    this.aiBusyKey = undefined;
                }
            }
        } finally {
            this.batchAiProgress = undefined;
            this.batchAiStopRequested = false;
            this.aiBusyKey = undefined;
            this.aiBusyAction = undefined;
            this.update();
            this.scheduleDraftSave();
        }

        const parts = [job.batch.done(rewrittenCount)];
        if (failedCount > 0) {
            parts.push(`${failedCount} en échec`);
        }
        if (processedCount < targets.length) {
            parts.push('lot interrompu');
        }
        this.messages.info(`${parts.join(', ')}.`);
    }

    protected translateAllPerCacheTexts(): Promise<void> {
        return this.runBatchOverPerCacheTexts(this.translationJob());
    }

    protected improveAllPerCacheTexts(): Promise<void> {
        return this.runBatchOverPerCacheTexts(this.improvementJob());
    }

    protected requestBatchAiStop(): void {
        this.batchAiStopRequested = true;
        this.update();
    }

    /** Avertit si la réécriture a fait dépasser la limite de Geocaching.com. */
    protected warnIfTooLong(target: 'global' | { geocacheId: number }, subject: string): void {
        const stats = this.getFinalLengthStats(target);
        if (stats.max > GC_LOG_MAX_LENGTH) {
            this.messages.warn(
                `${subject} dépasse la limite de ${GC_LOG_MAX_LENGTH} caractères (${stats.max}) : `
                + `Geocaching.com refusera l’envoi.`
            );
        }
    }

    /**
     * Signale l’échec d’un appel IA. `what` se lit dans la phrase (« pour la traduction »),
     * `agentLabel` est l’intitulé exact de la ligne des Réglages IA, pour que l’utilisateur
     * sache laquelle des deux assigner.
     */
    protected reportAiError(error: unknown, what: string, agentLabel: string): void {
        if (error instanceof NoLanguageModelError) {
            this.messages.error(
                `Aucun modèle IA n’est configuré pour ${what} (Réglages IA → « ${agentLabel} »)`
            );
            return;
        }
        console.error(`[GeocacheLogEditorWidget] ${what} error`, error);
        this.messages.error(`Erreur lors de ${what} : ${error}`);
    }

    /**
     * Bloc d'édition d'une géocache, en mode « texte différent par cache ».
     *
     * Rendu à travers `MemoizedFragment` (cf. render) : il n'est reconstruit que si
     * l'état dont il dépend a changé, et non à chaque frappe dans une autre cache.
     */
    protected renderPerCacheBlock(gc: GeocacheListItem): React.ReactNode {
        const dropZoneKey = `cache-${gc.id}`;
        const previewKeyPrefix = `per-preview-${gc.id}`;
        const overlayKey = `per-cache-overlay-${gc.id}`;
        const charCounterStats = this.getFinalLengthStats({ geocacheId: gc.id });
        const isTextSameAsGlobal = (this.perCacheText[gc.id] ?? '') === this.globalText;
        const aiSubjectId = getLogAiSubjectId(gc.id);

        return (
            <PerCacheBlock
                gc={gc}
                isSubmittedOk={this.isGeocacheSubmittedOk(gc.id)}
                isPendingDnf={this.isPendingDnf(gc.id)}
                isPendingAlreadyFound={this.isPendingAlreadyFound(gc.id)}
                submitStatus={this.perCacheSubmitStatus[gc.id]}
                submitReference={this.perCacheSubmitReference[gc.id]}
                submitError={this.perCacheSubmitError[gc.id]}
                onRetryUncertain={() => this.handleRetryUncertainSubmission(gc.id)}
                gpsVisit={this.gpsVisits[gc.id]}
                logType={this.getLogTypeForGeocacheId(gc.id)}
                onLogTypeChange={value => this.setLogTypeForGeocacheId(gc.id, value)}
                isFavorite={this.perCacheFavorite[gc.id] === true}
                onFavoriteChange={value => this.toggleFavoriteForGeocacheId(gc.id, value)}
                remainingFavoritePoints={this.getRemainingFavoritePoints()}
                favoritePointsPending={this.isFavoritePointsStockPending()}
                formatFavoritePercent={gc => this.formatFavoritePercent(gc)}
                getLogTypeLabel={value => this.getLogTypeLabel(value)}
                trackablesSummary={this.isGeocacheSubmittedOk(gc.id)
                    ? undefined
                    : describeTrackablesForGeocache(this.getTrackablesForGeocache(gc.id))}
                images={this.getImagesForGeocacheId(gc.id)}
                isImagesDisabled={this.isLoading || this.isSubmitting || this.isGeocacheSubmittedOk(gc.id)}
                isDragOver={this.dragOverDropZone === dropZoneKey}
                onAddFiles={files => this.addSelectedImages(files, { geocacheId: gc.id })}
                onRemoveImage={imageId => this.removeSelectedImage({ geocacheId: gc.id }, imageId)}
                onDragOverChange={active => {
                    const next = active ? dropZoneKey : undefined;
                    if (this.dragOverDropZone === next) {
                        return;
                    }
                    this.dragOverDropZone = next;
                    this.update();
                }}
                getPreviewUrl={file => this.getPreviewUrl(file)}
                isToolbarDisabled={this.isLoading || this.isSubmitting}
                activeCaretFormat={this.activeCaretFormat}
                isEditorActive={this.isEditorActive({ type: 'per-cache', geocacheId: gc.id })}
                onApplyFormat={(kind, placeholder) => this.applyMarkdownFormat(kind, placeholder)}
                onApplyPrefix={(prefix, placeholder) => this.applyMarkdownPrefix(prefix, placeholder)}
                onTranslate={() => { void this.translatePerCacheText(gc.id); }}
                translateDisabledReason={this.getTranslateDisabledReason()}
                isTranslating={this.aiBusyKey === gc.id && this.aiBusyAction === 'translate'}
                logLanguage={this.logLanguage}
                translationExecutionBadge={<GeoAppAiExecutionBadge
                    label='Traduction'
                    execution={this.aiExecutionService.getLatestExecution('log-translate', aiSubjectId)}
                />}
                onImprove={() => { void this.improvePerCacheText(gc.id); }}
                improveDisabledReason={this.getImproveDisabledReason()}
                isImproving={this.aiBusyKey === gc.id && this.aiBusyAction === 'improve'}
                improvementExecutionBadge={<GeoAppAiExecutionBadge
                    label='Correction'
                    execution={this.aiExecutionService.getLatestExecution('log-improve', aiSubjectId)}
                />}
                improvementModeLabel={getLogImprovementMode(this.improvementMode).label}
                canRevertAiEdit={this.preAiPerCacheText[gc.id] !== undefined}
                onRevertAiEdit={() => this.revertPerCacheAiEdit(gc.id)}
                globalText={this.globalText}
                globalTextExcerpt={this.getGlobalTextExcerpt()}
                onApplyGlobalText={() => this.applyGlobalTextToGeocache(gc.id)}
                isApplyGlobalTextDisabled={this.isLoading || this.isSubmitting || this.isGeocacheSubmittedOk(gc.id) || isTextSameAsGlobal}
                applyGlobalTextTitle={isTextSameAsGlobal
                    ? 'Ce texte est déjà identique au texte commun'
                    : `Remplacer ce texte par le texte commun :\n\n${this.getGlobalTextExcerpt()}`}
                text={this.perCacheText[gc.id] ?? ''}
                textareaProps={{
                    className: 'theia-input',
                    value: this.perCacheText[gc.id] ?? '',
                    onChange: e => {
                        const start = e.currentTarget.selectionStart;
                        const end = e.currentTarget.selectionEnd;
                        const newValue = e.target.value;
                        this.perCacheText = { ...this.perCacheText, [gc.id]: newValue };
                        this.refreshPatternAutocomplete(newValue, e.currentTarget, gc.id);
                        this.update();
                        this.scheduleRestoreSelection({ type: 'per-cache', geocacheId: gc.id }, start, end);
                    },
                    onKeyDown: e => this.handleTextAreaKeyDown(e, gc.id),
                    onBlur: () => this.handleTextAreaBlur(),
                    onFocus: () => { this.activeEditor = { type: 'per-cache', geocacheId: gc.id }; },
                    disabled: this.isGeocacheSubmittedOk(gc.id),
                    rows: 6,
                    style: { width: '100%', resize: 'vertical' },
                    placeholder: 'Texte (Markdown) - Tapez @ pour insérer un pattern'
                }}
                textareaRef={el => { this.perCacheTextAreas = { ...this.perCacheTextAreas, [gc.id]: el }; }}
                overlayKey={overlayKey}
                patternNames={this.getPatternsIndex().names}
                resolvePatternValue={(name, id) => this.resolvePatternValue(name, id)}
                onCaretChange={ta => this.refreshCaretFormat(ta)}
                onScrollSync={(key, ta) => this.syncOverlayScroll(key, ta)}
                registerTextarea={(key, el) => { this.overlayTextareas[key] = el; }}
                registerOverlay={(key, el) => { this.overlayElements[key] = el; }}
                autocompleteOpen={this.patternAutocompleteOpen && this.patternAutocompleteTargetGeocacheId === gc.id}
                autocompleteSuggestions={this.patternAutocompleteSuggestions}
                autocompleteActiveIndex={this.patternAutocompleteActiveIndex}
                autocompletePosition={this.patternAutocompletePosition}
                onAutocompleteHover={idx => { this.patternAutocompleteActiveIndex = idx; this.update(); }}
                onAutocompleteClick={s => this.applyPatternSuggestion(s)}
                charCounterStats={charCounterStats}
                resolvedText={this.resolveAllPatterns(this.perCacheText[gc.id] ?? '', gc.id)}
                previewKeyPrefix={previewKeyPrefix}
                isPreviewOpen={this.openMarkdownPreviews.has(previewKeyPrefix)}
                onPreviewToggle={open => {
                    if (open) {
                        this.openMarkdownPreviews.add(previewKeyPrefix);
                    } else {
                        this.openMarkdownPreviews.delete(previewKeyPrefix);
                    }
                    this.update();
                }}
            />
        );
    }

    protected render(): React.ReactNode {
        const allSubmitted = this.geocaches.length > 0 && this.geocaches.every(gc => this.isGeocacheSubmittedOk(gc.id));
        const remainingFavoritePoints = this.getRemainingFavoritePoints();
        const favoritePointsPending = this.isFavoritePointsStockPending();
        // Une synchronisation ratée laisse le stock inconnu : le bouton doit rester
        // cliquable pour réessayer, seul un appel en vol le désactive.
        const favoritePointsSyncing = this.isSyncingFavoritePoints || this.isFetchingFavoritePoints;
        const canPrev = !this.isLoadingHistory && this.logHistory.length > 0 && (this.logHistoryCursor < this.logHistory.length - 1);
        const canNext = !this.isLoadingHistory && this.logHistory.length > 0 && (this.logHistoryCursor > 0);
        const canSubmit = this.getGeocachesToSubmit().length > 0 || this.getProblemsToSend().length > 0;
        const submitTitle = this.geocaches.length > 0 && !canSubmit
            ? 'Aucune géocache à envoyer (déjà envoyées ou en "Ne pas loguer")'
            : 'Envoyer le(s) log(s) sur Geocaching.com via le backend';
        const pendingAlreadyFound = this.getPendingAlreadyFoundGeocaches();
        const globalPreviewKey = 'global-preview';
        const globalOverlayKey = 'global-overlay';
        const globalDropZoneKey = 'global';
        const globalAiSubjectId = getLogAiSubjectId('global');
        const charCounterStats = this.getFinalLengthStats('global');

        return (
            <div
                className='geoapp-log-editor'
                // Les accents d'état vivent dans `constants.ts` (les icônes SVG les
                // dessinent aussi) : posés ici une fois, ils descendent par héritage
                // jusqu'au tableau, aux blocs par cache et aux badges.
                style={{
                    ['--geoapp-log-found-accent' as any]: ALREADY_FOUND_ACCENT,
                    ['--geoapp-log-found-bg' as any]: ALREADY_FOUND_ROW_BACKGROUND,
                    ['--geoapp-log-logged-accent' as any]: JUST_LOGGED_ACCENT,
                    ['--geoapp-log-logged-bg' as any]: JUST_LOGGED_ROW_BACKGROUND,
                    ['--geoapp-log-dnf-accent' as any]: DNF_ACCENT,
                    ['--geoapp-log-dnf-bg' as any]: DNF_ROW_BACKGROUND,
                }}
            >
                <LogEditorHeader
                    geocacheCount={this.geocacheIds.length}
                    loadedCount={this.geocaches.length}
                    isLoading={this.isLoading}
                    isLoadingHistory={this.isLoadingHistory}
                    canPrev={canPrev}
                    canNext={canNext}
                    isSubmitting={this.isSubmitting}
                    submitProgress={this.submitProgress}
                    canSubmit={canSubmit}
                    submitTitle={submitTitle}
                    stopRequested={this.stopRequested}
                    onNavigateHistory={delta => this.navigateHistory(delta)}
                    onSubmit={() => { void this.submitLogsToGeocaching(); }}
                    onRequestStop={() => this.requestSubmitStop()}
                    onCopyFieldNotes={() => { void this.copyFieldNotes(); }}
                    onDownloadFieldNotes={() => this.downloadFieldNotes()}
                />

                {this.submitProgress && (
                    <SubmitProgress
                        progress={this.submitProgress}
                        stopRequested={this.stopRequested}
                    />
                )}

                {this.restoredDraftAt && (
                    <DraftBanner
                        restoredDraftAt={this.restoredDraftAt}
                        onDiscard={() => this.discardRestoredDraft()}
                        onDismiss={() => { this.restoredDraftAt = undefined; this.update(); }}
                    />
                )}

                <div className='geoapp-log-counters'>
                    {this.lastSubmitSummary && (
                        <div className='geoapp-log-counters__summary'>
                            Résultat: {this.lastSubmitSummary.ok} ok, {this.lastSubmitSummary.failed} échec(s)
                            {this.lastSubmitSummary.uncertain > 0 && `, ${this.lastSubmitSummary.uncertain} à vérifier`}
                        </div>
                    )}
                    <div className='geoapp-log-counters__group'>
                        <div className='geoapp-log-counters__item'>
                            <strong>PF disponibles:</strong>
                            {favoritePointsSyncing ? '⏳' : (this.favoritePointsKnown ? this.totalFavoritePoints : '—')}
                            <button
                                className='theia-button secondary geoapp-log-button--icon'
                                onClick={() => { void this.syncFavoritePoints({ force: true }); }}
                                disabled={favoritePointsSyncing || this.isSubmitting}
                                title='Resynchroniser le stock de points favoris depuis Geocaching.com'
                            >
                                ⟳
                            </button>
                        </div>
                        <div className='geoapp-log-counters__item'>
                            <strong>PF restants:</strong>{' '}
                            <span className={remainingFavoritePoints === 0 ? 'geoapp-log-counters__empty' : undefined}>
                                {remainingFavoritePoints}
                            </span>
                        </div>
                        <div className='geoapp-log-counters__item'>
                            <strong>Trouvailles:</strong> {this.userFindsCount}
                            <button
                                className='theia-button secondary geoapp-log-button--icon'
                                onClick={() => { void this.refreshUserFindsCount(); }}
                                disabled={this.isRefreshingFindsCount || this.isSubmitting}
                                title='Resynchroniser le nombre de trouvailles depuis Geocaching.com (base de @cache_count)'
                            >
                                {this.isRefreshingFindsCount ? '⏳' : '⟳'}
                            </button>
                        </div>
                    </div>
                </div>

                <PatternsSection
                    allPatternsCount={this.getAllPatterns().length}
                    builtinPatterns={this.getBuiltinPatterns()}
                    customPatterns={this.customPatterns}
                    resolvePatternValue={(name, id) => this.resolvePatternValue(name, id)}
                    firstGeocacheId={this.geocaches[0]?.id ?? null}
                    editingPattern={this.editingPattern}
                    patternNameInput={this.patternNameInput}
                    patternContentInput={this.patternContentInput}
                    onPatternNameInputChange={value => { this.patternNameInput = value; this.update(); }}
                    onPatternContentInputChange={value => { this.patternContentInput = value; this.update(); }}
                    onEditPattern={p => {
                        this.editingPattern = p;
                        this.patternNameInput = p.name;
                        this.patternContentInput = p.content;
                        this.update();
                    }}
                    onDeletePattern={id => this.deletePattern(id)}
                    onAddPattern={() => this.addPattern(this.patternNameInput, this.patternContentInput)}
                    onUpdatePattern={() => this.updatePattern(this.editingPattern!.id, this.patternNameInput, this.patternContentInput)}
                    onCancelEditPattern={() => {
                        this.editingPattern = null;
                        this.patternNameInput = '';
                        this.patternContentInput = '';
                        this.update();
                    }}
                />

                {!this.isLoading && this.geocaches.length > 0 && (
                    <div className='geoapp-log-editor__table-wrapper'>
                        <GeocacheLogEditorGeocachesTable
                            data={this.geocaches}
                            logType={this.logType}
                            perCacheLogType={this.perCacheLogType}
                            perCacheFavorite={this.perCacheFavorite}
                            perCacheSubmitStatus={this.perCacheSubmitStatus}
                            perCacheSubmitReference={this.perCacheSubmitReference}
                            perCacheSubmitError={this.perCacheSubmitError}
                            onToggleFavorite={this.handleTableToggleFavorite}
                            onToggleLogType={this.handleTableToggleLogType}
                            onRetryUncertain={this.handleRetryUncertainSubmission}
                            onReorder={this.handleTableReorder}
                            reorderDisabled={this.isSubmitting}
                            remainingFavoritePoints={remainingFavoritePoints}
                            favoritePointsPending={favoritePointsPending}
                            outingFlags={this.outingFlags}
                            gpsVisits={this.gpsVisits}
                            maxHeight={220}
                        />
                    </div>
                )}

                {!this.isLoading && this.geocaches.length > 0 && this.renderProblemReportsSection()}

                {!this.isLoading && this.geocaches.length > 0
                    && this.renderTrackablesSection(this.isSubmitting || allSubmitted)}
                {!this.isLoading && this.renderCacheTrackablesBlock()}

                {allSubmitted && (
                    <div className='geoapp-log-editor__all-submitted'>
                        ✅ Tous les logs ont été envoyés.
                    </div>
                )}

                <GlobalLogEditor
                    logDate={this.logDate}
                    onLogDateChange={value => this.setLogDate(value)}
                    isLogDatePinned={this.isLogDatePinned}
                    onToggleLogDatePin={() => this.toggleLogDatePin()}
                    translationLanguages={this.getTranslationLanguages()}
                    logLanguage={this.logLanguage}
                    onLogLanguageChange={value => this.setLogLanguage(value)}
                    isLogLanguagePinned={this.isLogLanguagePinned}
                    onToggleLogLanguagePin={() => this.toggleLogLanguagePin()}
                    isLanguageMenuOpen={this.isLanguageMenuOpen}
                    onToggleLanguageMenu={() => this.toggleLanguageMenu()}
                    onCloseLanguageMenu={() => this.closeLanguageMenu()}
                    onTranslate={() => { void this.translateGlobalText(); }}
                    translateDisabledReason={this.getTranslateDisabledReason()}
                    isTranslating={this.aiBusyKey === 'global' && this.aiBusyAction === 'translate'}
                    translationExecutionBadge={<GeoAppAiExecutionBadge
                        label='Traduction'
                        execution={this.aiExecutionService.getLatestExecution('log-translate', globalAiSubjectId)}
                    />}
                    improvementMode={this.improvementMode}
                    isImprovementMenuOpen={this.isImprovementMenuOpen}
                    onToggleImprovementMenu={() => this.toggleImprovementMenu()}
                    onCloseImprovementMenu={() => this.closeImprovementMenu()}
                    onSelectImprovementMode={mode => this.setImprovementMode(mode)}
                    onImprove={() => { void this.improveGlobalText(); }}
                    improveDisabledReason={this.getImproveDisabledReason()}
                    isImproving={this.aiBusyKey === 'global' && this.aiBusyAction === 'improve'}
                    improvementExecutionBadge={<GeoAppAiExecutionBadge
                        label='Correction'
                        execution={this.aiExecutionService.getLatestExecution('log-improve', globalAiSubjectId)}
                    />}
                    canRevertAiEdit={this.preAiGlobalText !== undefined}
                    onRevertAiEdit={() => this.revertGlobalAiEdit()}
                    logType={this.logType}
                    onLogTypeChange={value => this.setGlobalLogType(value)}
                    pendingAlreadyFoundCount={pendingAlreadyFound.length}
                    pendingAlreadyFoundCodes={pendingAlreadyFound.map(gc => gc.gc_code).join(', ')}
                    useSameTextForAll={this.useSameTextForAll}
                    onToggleUseSameTextForAll={checked => this.toggleUseSameTextForAll(checked)}
                    globalText={this.globalText}
                    globalTextExcerpt={this.getGlobalTextExcerpt()}
                    onApplyGlobalTextToAll={() => { void this.applyGlobalTextToAllGeocaches(); }}
                    historyDropdownOpen={this.historyDropdownOpen}
                    onToggleHistoryDropdown={() => { this.historyDropdownOpen = !this.historyDropdownOpen; this.update(); }}
                    logHistory={this.logHistory}
                    onApplyHistoryTextOnly={entry => this.applyHistoryTextOnly(entry)}
                    canUseHistory={!this.isLoading && !this.isSubmitting && !allSubmitted}
                    isToolbarDisabled={this.isLoading || this.isSubmitting || allSubmitted}
                    activeCaretFormat={this.activeCaretFormat}
                    isEditorActive={this.isEditorActive({ type: 'global' })}
                    onApplyFormat={(kind, placeholder) => this.applyMarkdownFormat(kind, placeholder)}
                    onApplyPrefix={(prefix, placeholder) => this.applyMarkdownPrefix(prefix, placeholder)}
                    textareaProps={{
                        className: 'theia-input',
                        value: this.globalText,
                        onChange: e => {
                            const start = e.currentTarget.selectionStart;
                            const end = e.currentTarget.selectionEnd;
                            this.globalText = e.currentTarget.value;
                            this.refreshPatternAutocomplete(e.currentTarget.value, e.currentTarget, null);
                            this.update();
                            this.scheduleRestoreSelection({ type: 'global' }, start, end);
                        },
                        onKeyDown: e => this.handleTextAreaKeyDown(e, null),
                        onBlur: () => this.handleTextAreaBlur(),
                        onFocus: () => { this.activeEditor = { type: 'global' }; },
                        rows: 10,
                        style: { width: '100%', resize: 'vertical' },
                    }}
                    textareaRef={el => { this.globalTextArea = el; }}
                    overlayKey={globalOverlayKey}
                    patternNames={this.getPatternsIndex().names}
                    resolvePatternValue={(name, id) => this.resolvePatternValue(name, id)}
                    onCaretChange={ta => this.refreshCaretFormat(ta)}
                    onScrollSync={(key, ta) => this.syncOverlayScroll(key, ta)}
                    registerTextarea={(key, el) => { this.overlayTextareas[key] = el; }}
                    registerOverlay={(key, el) => { this.overlayElements[key] = el; }}
                    isTextareaDisabled={this.geocaches.length > 0 && this.geocaches.every(gc => this.isGeocacheSubmittedOk(gc.id))}
                    autocompleteOpen={this.patternAutocompleteOpen && this.patternAutocompleteTargetGeocacheId === null}
                    autocompleteSuggestions={this.patternAutocompleteSuggestions}
                    autocompleteActiveIndex={this.patternAutocompleteActiveIndex}
                    autocompletePosition={this.patternAutocompletePosition}
                    onAutocompleteHover={idx => { this.patternAutocompleteActiveIndex = idx; this.update(); }}
                    onAutocompleteClick={s => this.applyPatternSuggestion(s)}
                    charCounterStats={charCounterStats}
                    images={this.globalImages}
                    isImagesDisabled={this.isLoading || this.isSubmitting || allSubmitted}
                    isDragOver={this.dragOverDropZone === globalDropZoneKey}
                    onAddFiles={files => this.addSelectedImages(files, 'global')}
                    onRemoveImage={imageId => this.removeSelectedImage('global', imageId)}
                    onDragOverChange={active => {
                        const next = active ? globalDropZoneKey : undefined;
                        if (this.dragOverDropZone === next) {
                            return;
                        }
                        this.dragOverDropZone = next;
                        this.update();
                    }}
                    getPreviewUrl={file => this.getPreviewUrl(file)}
                    resolvedText={this.resolveAllPatterns(this.globalText, this.geocaches[0]?.id ?? null)}
                    previewKeyPrefix={globalPreviewKey}
                    isPreviewOpen={this.openMarkdownPreviews.has(globalPreviewKey)}
                    onPreviewToggle={open => {
                        if (open) {
                            this.openMarkdownPreviews.add(globalPreviewKey);
                        } else {
                            this.openMarkdownPreviews.delete(globalPreviewKey);
                        }
                        this.update();
                    }}
                />

                {this.isLoading && (
                    <div className='geoapp-log-editor__muted'>
                        Chargement…
                    </div>
                )}

                {!this.isLoading && this.geocaches.length === 0 && (
                    <div className='geoapp-log-editor__muted'>
                        Aucune géocache
                    </div>
                )}

                {!this.isLoading && this.geocaches.length > 0 && !this.useSameTextForAll && (
                    <BatchAiBar
                        languages={this.getTranslationLanguages()}
                        logLanguage={this.logLanguage}
                        isLogLanguagePinned={this.isLogLanguagePinned}
                        translateDisabledReason={this.getTranslateDisabledReason()}
                        improvementMode={this.improvementMode}
                        improveDisabledReason={this.getImproveDisabledReason()}
                        disabled={this.isLoading || this.isSubmitting}
                        progress={this.batchAiProgress}
                        runningAction={this.aiBusyAction}
                        stopRequested={this.batchAiStopRequested}
                        isLanguageMenuOpen={this.isLanguageMenuOpen}
                        onToggleLanguageMenu={() => this.toggleLanguageMenu()}
                        onCloseLanguageMenu={() => this.closeLanguageMenu()}
                        onSelectLanguage={value => this.setLogLanguage(value)}
                        onToggleLogLanguagePin={() => this.toggleLogLanguagePin()}
                        onTranslateAll={() => { void this.translateAllPerCacheTexts(); }}
                        isImprovementMenuOpen={this.isImprovementMenuOpen}
                        onToggleImprovementMenu={() => this.toggleImprovementMenu()}
                        onCloseImprovementMenu={() => this.closeImprovementMenu()}
                        onSelectImprovementMode={mode => this.setImprovementMode(mode)}
                        onImproveAll={() => { void this.improveAllPerCacheTexts(); }}
                        onRequestStop={() => this.requestBatchAiStop()}
                    />
                )}

                {!this.isLoading && this.geocaches.length > 0 && !this.useSameTextForAll && (
                    <VirtualizedList
                        className='geoapp-log-editor__blocks'
                        items={this.geocaches}
                        itemKey={gc => gc.id}
                        // Bloc typique : en-tête, contrôles, photos, toolbar,
                        // textarea 6 lignes, aperçu fermé. Mesuré ensuite.
                        estimatedItemHeight={440}
                        gap={10}
                        overscan={800}
                        renderItem={gc => {
                            const previewKey = `per-preview-${gc.id}`;
                            const autocompleteHere = this.patternAutocompleteOpen
                                && this.patternAutocompleteTargetGeocacheId === gc.id;
                            return (
                                <MemoizedFragment
                                    // Tout ce que le bloc lit dans l'état du widget. Une frappe ne
                                    // change que le texte de la cache éditée : les autres blocs sont
                                    // alors sautés au lieu d'être redessinés.
                                    deps={[
                                        gc,
                                        this.geocaches,
                                        this.perCacheText[gc.id],
                                        this.globalText,
                                        this.perCacheLogType,
                                        this.logType,
                                        this.perCacheFavorite[gc.id] === true,
                                        remainingFavoritePoints,
                                        favoritePointsPending,
                                        this.perCacheSubmitStatus[gc.id],
                                        this.perCacheSubmitReference[gc.id],
                                        this.perCacheSubmitError[gc.id],
                                        this.isLoading,
                                        this.isSubmitting,
                                        // Appels IA : l'indicateur d'appel en cours et la
                                        // disponibilité du retour à l'original sont par bloc.
                                        // L'action compte autant que la clé : c'est elle qui
                                        // décide lequel des deux boutons montre le spinner.
                                        this.aiBusyKey === gc.id ? this.aiBusyAction : undefined,
                                        this.logLanguage,
                                        this.improvementMode,
                                        this.preAiPerCacheText[gc.id],
                                        this.customPatterns,
                                        this.userFindsCount,
                                        this.logDate,
                                        this.trackableInventory,
                                        this.trackableSelection,
                                        this.perCacheImages[gc.id],
                                        this.dragOverDropZone === `cache-${gc.id}`,
                                        this.isEditorActive({ type: 'per-cache', geocacheId: gc.id })
                                            ? this.activeCaretFormat
                                            : undefined,
                                        autocompleteHere ? this.patternAutocompleteSuggestions : undefined,
                                        autocompleteHere ? this.patternAutocompletePosition : undefined,
                                        autocompleteHere ? this.patternAutocompleteActiveIndex : undefined,
                                        this.openMarkdownPreviews.has(previewKey),
                                    ]}
                                    render={() => this.renderPerCacheBlock(gc)}
                                />
                            );
                        }}
                    />
                )}

                {/* L'envoi est l'aboutissement du formulaire : le bouton est répété
                    en bas pour éviter de remonter tout en haut de la page. */}
                {!this.isLoading && this.geocaches.length > 0 && (
                    <div className='geoapp-log-footer'>
                        <SubmitActions
                            isLoading={this.isLoading}
                            isSubmitting={this.isSubmitting}
                            submitProgress={this.submitProgress}
                            canSubmit={canSubmit}
                            submitTitle={submitTitle}
                            stopRequested={this.stopRequested}
                            onSubmit={() => { void this.submitLogsToGeocaching(); }}
                            onRequestStop={() => this.requestSubmitStop()}
                        />
                    </div>
                )}
            </div>
        );
    }
}
