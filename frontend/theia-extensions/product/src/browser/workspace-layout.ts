/**
 * Espaces de travail GeoApp : moteur de disposition.
 *
 * Déplace les widgets existants entre les zones du shell (main/bottom/left/
 * right) selon des presets, sans jamais fermer ni disposer un widget. La
 * disposition initiale est capturée à la première commutation ; une fois
 * restaurée elle est oubliée — le preset suivant capture la nouvelle base.
 */

import { inject, injectable, postConstruct } from '@theia/core/shared/inversify';
import { ApplicationShell, WidgetManager, MAXIMIZED_CLASS } from '@theia/core/lib/browser';
import { MessageService } from '@theia/core/lib/common/message-service';
import { Widget } from '@theia/core/shared/@lumino/widgets';
import { MapWidgetFactory } from 'theia-ide-zones-ext/lib/browser/map/map-widget-factory';
import { MapWidget } from 'theia-ide-zones-ext/lib/browser/map/map-widget';
import { ZonesTreeWidget } from 'theia-ide-zones-ext/lib/browser/zones-tree-widget';
import { ZoneGeocachesWidget } from 'theia-ide-zones-ext/lib/browser/zone-geocaches-widget';
import { GeocacheDetailsWidget } from 'theia-ide-zones-ext/lib/browser/geocache-details-widget';
import { PresetId } from './workspace-presets';

export type Area = 'main' | 'bottom' | 'left' | 'right';

export interface Placement {
    area: Area;
    /** Voisins d'onglet à la capture (pour repositionner au même endroit). */
    before?: Widget;
    after?: Widget;
    index: number;
}

export interface Snapshot {
    expanded: Record<'left' | 'right' | 'bottom', boolean>;
    /** Onglet courant de chaque groupe d'onglets, par zone. */
    selected: Map<Area, Widget[]>;
    maximized?: 'main' | 'bottom';
    /** Origine de chaque widget déplacé depuis la capture. */
    placements: Map<Widget, Placement>;
    /** Widget courant de la zone main à la capture. */
    main?: Widget;
}

const CHAT_WIDGET_ID = 'chat-view-widget';
const TASKS_WIDGET_ID = 'geoapp.tasks';
const FRIENDS_WIDGET_ID = 'geocaching-friends-widget';
const OUTING_WIDGET_ID = 'geoapp.outing.plan';
const MAP_MANAGER_ID = 'geoapp-map-manager';
const ALPHABETS_ID = 'alphabets-list';
const PLUGINS_BROWSER_ID = 'mysterai-plugins-browser';
const CALCULATOR_ID = 'geoapp.calculator';

/** Origine canonique des widgets créés par un preset (pour le retour à la base). */
const CANONICAL: Readonly<Record<string, Area>> = {
    [MAP_MANAGER_ID]: 'left',
    [CALCULATOR_ID]: 'left',
    [FRIENDS_WIDGET_ID]: 'main',
    [OUTING_WIDGET_ID]: 'main',
};

@injectable()
export class WorkspaceLayout {
    @inject(ApplicationShell) protected readonly shell!: ApplicationShell;
    @inject(WidgetManager) protected readonly widgetManager!: WidgetManager;
    @inject(MapWidgetFactory) protected readonly mapFactory!: MapWidgetFactory;
    @inject(MessageService) protected readonly messages!: MessageService;

    private baseline?: Snapshot;
    private busy = false;
    private activePreset?: PresetId;
    /** Widgets déplacés par le preset courant (remise sans déranger les autres). */
    private presetMoves = new Set<Widget>();
    /** Derniers widgets vus actifs par catégorie. */
    private lastDetail?: GeocacheDetailsWidget;
    private lastZone?: ZoneGeocachesWidget;

    @postConstruct()
    protected init(): void {
        this.shell.onDidChangeCurrentWidget(({ newValue }) => {
            if (newValue instanceof GeocacheDetailsWidget) {
                this.lastDetail = newValue;
            } else if (newValue instanceof ZoneGeocachesWidget) {
                this.lastZone = newValue;
            }
        });
    }

    get currentPreset(): PresetId | undefined {
        return this.activePreset;
    }

    get hasBaseline(): boolean {
        return this.baseline !== undefined;
    }

    /* ---------------- capture ---------------- */

    private placementOf(widget: Widget): Placement | undefined {
        const area = this.shell.getAreaFor(widget) as Area | undefined;
        if (!area || (area !== 'main' && area !== 'bottom' && area !== 'left' && area !== 'right')) {
            return undefined;
        }
        const tabBar = this.shell.getTabBarFor(widget);
        const titles = tabBar ? Array.from(tabBar.titles) : [];
        const index = titles.findIndex(t => t.owner === widget);
        return {
            area,
            index,
            before: index > 0 ? titles[index - 1].owner : undefined,
            after: index >= 0 && index < titles.length - 1 ? titles[index + 1].owner : undefined,
        };
    }

    private selectedIn(area: Area): Widget[] {
        if (area === 'left' || area === 'right') {
            const handler = area === 'left' ? this.shell.leftPanelHandler : this.shell.rightPanelHandler;
            const owner = handler.tabBar.currentTitle?.owner;
            return owner ? [owner] : [];
        }
        const panel = area === 'main' ? this.shell.mainPanel : this.shell.bottomPanel;
        const seen = new Set<Widget>();
        const selected: Widget[] = [];
        for (const bar of panel.tabBars()) {
            const owner = bar.currentTitle?.owner;
            if (owner && !seen.has(owner)) {
                seen.add(owner);
                selected.push(owner);
            }
        }
        return selected;
    }

    private capture(): Snapshot {
        const snapshot: Snapshot = {
            expanded: {
                left: this.shell.isExpanded('left'),
                right: this.shell.isExpanded('right'),
                bottom: this.shell.isExpanded('bottom'),
            },
            selected: new Map<Area, Widget[]>([
                ['main', this.selectedIn('main')],
                ['bottom', this.selectedIn('bottom')],
                ['left', this.selectedIn('left')],
                ['right', this.selectedIn('right')],
            ]),
            placements: new Map(),
            main: this.shell.getCurrentWidget('main'),
        };
        if (this.shell.mainPanel.hasClass(MAXIMIZED_CLASS)) {
            snapshot.maximized = 'main';
        } else if (this.shell.bottomPanel.hasClass(MAXIMIZED_CLASS)) {
            snapshot.maximized = 'bottom';
        }
        return snapshot;
    }

    /* ---------------- déplacements ---------------- */

    private live(widget: Widget | undefined): widget is Widget {
        return !!widget && !widget.isDisposed && widget.isAttached;
    }

    private areaOf(widget: Widget): Area | undefined {
        const area = this.shell.getAreaFor(widget) as Area | undefined;
        return area === 'main' || area === 'bottom' || area === 'left' || area === 'right' ? area : undefined;
    }

    /** Enregistre l'origine d'un widget avant son premier déplacement. */
    private rememberOrigin(widget: Widget): void {
        if (!this.baseline || this.baseline.placements.has(widget)) {
            return;
        }
        const placement = this.placementOf(widget);
        if (placement) {
            this.baseline.placements.set(widget, placement);
        }
    }

    private async moveTo(widget: Widget, area: Area, ref?: Widget): Promise<void> {
        const current = this.areaOf(widget);
        if (current === area) {
            return;
        }
        this.rememberOrigin(widget);
        await this.shell.addWidget(widget, ref && this.live(ref) && this.areaOf(ref) === area
            ? { area, mode: 'tab-after', ref }
            : { area });
        this.presetMoves.add(widget);
    }

    /**
     * Widget déjà dans la zone demandée, ou créé via le WidgetManager et
     * attaché. Lève une erreur explicite pour un widget en fenêtre secondaire
     * (jamais re-parenté) ou introuvable.
     */
    private async ensure(id: string, area: Area): Promise<Widget> {
        const inArea = this.shell.getWidgets(area).find(w => w.id === id);
        if (inArea) {
            return inArea;
        }
        let widget = this.widgetManager.getWidgets(id)[0];
        if (widget && this.shell.getAreaFor(widget) === 'secondaryWindow') {
            throw new Error(`Le panneau « ${widget.title.label || id} » est ouvert dans une fenêtre séparée.`);
        }
        if (!widget) {
            widget = await this.widgetManager.getOrCreateWidget(id);
            // Origine canonique enregistrée AVANT l'attachement : les widgets
            // créés par un preset ne restent pas « volés » après restauration.
            const canonical = CANONICAL[id];
            if (canonical && canonical !== area && this.baseline) {
                this.baseline.placements.set(widget, { area: canonical, index: -1 });
            }
        }
        await this.moveTo(widget, area);
        if (!widget.isAttached) {
            await this.shell.addWidget(widget, { area });
        }
        return widget;
    }

    private selectSide(area: 'left' | 'right', widget: Widget): void {
        const handler = area === 'left' ? this.shell.leftPanelHandler : this.shell.rightPanelHandler;
        if (handler.tabBar.currentTitle !== widget.title) {
            handler.tabBar.currentTitle = widget.title;
        }
        if (!this.shell.isExpanded(area)) {
            this.shell.expandPanel(area);
        }
    }

    private async revealInGroup(widget: Widget): Promise<void> {
        try {
            await this.shell.revealWidget(widget.id);
        } catch {
            // Onglet disparu entre-temps : ignorer.
        }
    }

    private unmaximize(): void {
        if (this.shell.mainPanel.hasClass(MAXIMIZED_CLASS)) {
            this.shell.doToggleMaximized(this.shell.mainPanel);
        } else if (this.shell.bottomPanel.hasClass(MAXIMIZED_CLASS)) {
            this.shell.doToggleMaximized(this.shell.bottomPanel);
        }
    }

    private async collapseSide(area: 'left' | 'right' | 'bottom'): Promise<void> {
        if (this.shell.isExpanded(area)) {
            await this.shell.collapsePanel(area);
        }
    }

    private relevantDetail(): GeocacheDetailsWidget | undefined {
        const current = this.shell.currentWidget;
        if (current instanceof GeocacheDetailsWidget && this.live(current)) {
            return current;
        }
        if (this.live(this.lastDetail)) {
            return this.lastDetail;
        }
        return this.shell.getWidgets('main').find((w): w is GeocacheDetailsWidget => w instanceof GeocacheDetailsWidget);
    }

    private relevantZone(): ZoneGeocachesWidget | undefined {
        const current = this.shell.currentWidget;
        if (current instanceof ZoneGeocachesWidget && this.live(current)) {
            return current;
        }
        if (this.live(this.lastZone)) {
            return this.lastZone;
        }
        return this.shell.getWidgets('main').find((w): w is ZoneGeocachesWidget => w instanceof ZoneGeocachesWidget);
    }

    /* ---------------- application ---------------- */

    async applyPreset(id: PresetId): Promise<void> {
        if (this.busy) {
            return;
        }
        this.busy = true;
        try {
            if (!this.baseline) {
                this.baseline = this.capture();
            }
            this.unmaximize();
            await this.applyPresetInner(id);
            this.activePreset = id;
        } catch (error) {
            this.activePreset = undefined;
            console.error('WorkspaceLayout: preset failed', error);
            this.messages.error('Impossible d’appliquer l’espace de travail : ' + ((error as Error)?.message ?? error));
            try {
                await this.restoreInner();
            } catch (rollbackError) {
                console.error('WorkspaceLayout: rollback failed', rollbackError);
                this.messages.warn('Le retour à la disposition de départ a partiellement échoué.');
            }
        } finally {
            this.busy = false;
        }
    }

    /** Widget non-carte courant de main, sinon la base si elle y vit encore. */
    private targetMain(): Widget | undefined {
        const current = this.shell.getCurrentWidget('main');
        if (current && !(current instanceof MapWidget)) {
            return current;
        }
        const original = this.baseline?.main;
        if (this.live(original) && this.areaOf(original) === 'main') {
            return original;
        }
        return current;
    }

    private async applyPresetInner(id: PresetId): Promise<void> {
        if (id === 'focus') {
            // Maximiser le centre en conservant l'onglet actuellement choisi ;
            // les widgets déplacés par le preset précédent restent où ils sont.
            if (!this.shell.mainPanel.hasClass(MAXIMIZED_CLASS)) {
                this.shell.doToggleMaximized(this.shell.mainPanel);
            }
            return;
        }

        const needed = new Set<Widget>();
        const sideSelected: Array<['left' | 'right', Widget]> = [];
        let wantedMain = this.targetMain();
        let collapseBottom = true;
        let bottomTarget: Widget | undefined;

        const side = (area: 'left' | 'right', w: Widget | undefined): void => {
            if (w) {
                needed.add(w);
                sideSelected.push([area, w]);
            }
        };

        switch (id) {
            case 'explore': {
                const map = this.mapFactory.findMap(MapWidget.ID) ?? await this.mapFactory.openGeneralMap();
                await this.moveTo(map, 'main');
                needed.add(map);
                wantedMain = map;
                side('left', await this.ensure(ZonesTreeWidget.ID, 'left'));
                side('right', await this.ensure(MAP_MANAGER_ID, 'right'));
                break;
            }
            case 'solve': {
                side('left', await this.ensure(ALPHABETS_ID, 'left'));
                const plugins = await this.ensure(PLUGINS_BROWSER_ID, 'left');
                side('right', await this.ensure(CALCULATOR_ID, 'right'));
                needed.add(plugins);
                sideSelected.push(['left', plugins]);
                const detail = this.relevantDetail();
                if (detail) {
                    wantedMain = detail;
                    needed.add(detail);
                } else {
                    this.messages.info('Ouvrez une fiche depuis la recherche ou le tableau pour compléter cet espace.');
                }
                break;
            }
            case 'ai': {
                side('left', await this.ensure(ZonesTreeWidget.ID, 'left'));
                side('right', await this.ensure(CHAT_WIDGET_ID, 'right'));
                const detail = this.relevantDetail() ?? this.relevantZone();
                if (detail) {
                    wantedMain = detail;
                    needed.add(detail);
                }
                break;
            }
            case 'outing': {
                const zone = this.relevantZone();
                side('left', await this.ensure(ZonesTreeWidget.ID, 'left'));
                needed.add(await this.ensure(FRIENDS_WIDGET_ID, 'right'));
                side('right', await this.ensure(OUTING_WIDGET_ID, 'right'));
                let map: MapWidget | undefined;
                if (zone) {
                    const status = zone.getZoneStatus();
                    if (status) {
                        map = this.mapFactory.findMap(`geoapp-map-zone-${status.id}`) ?? await zone.openWorkspaceMap();
                    }
                }
                map ??= this.mapFactory.findMap(MapWidget.ID) ?? await this.mapFactory.openGeneralMap();
                await this.moveTo(map, 'bottom');
                needed.add(map);
                bottomTarget = map;
                collapseBottom = false;
                if (zone) {
                    wantedMain = zone;
                    needed.add(zone);
                }
                break;
            }
            case 'data': {
                side('left', await this.ensure(ZonesTreeWidget.ID, 'left'));
                side('right', await this.ensure(TASKS_WIDGET_ID, 'right'));
                const zone = this.relevantZone();
                if (zone) {
                    wantedMain = zone;
                    needed.add(zone);
                }
                break;
            }
        }

        // Remettre à leur origine les widgets déplacés par le preset
        // précédent et inutiles ici, sans toucher les autres onglets.
        for (const w of [...this.presetMoves]) {
            if (!needed.has(w)) {
                this.presetMoves.delete(w);
                await this.moveBack(w);
            }
        }

        // Sélections latérales et révélations APRÈS les déplacements.
        for (const [area, w] of sideSelected) {
            this.selectSide(area, w);
        }
        if (bottomTarget && !this.shell.isExpanded('bottom')) {
            this.shell.expandPanel('bottom');
        }
        if (collapseBottom) {
            await this.collapseSide('bottom');
        }
        if (bottomTarget) {
            await this.revealInGroup(bottomTarget);
        }
        if (this.live(wantedMain) && this.areaOf(wantedMain) === 'main') {
            await this.revealInGroup(wantedMain);
        }

        // Fenêtre étroite : garder le centre utilisable.
        if (window.innerWidth < 760) {
            await this.collapseSide('left');
            await this.collapseSide('right');
        }

        await this.shell.pendingUpdates;
    }

    /* ---------------- restauration ---------------- */

    async restore(): Promise<void> {
        if (this.busy) {
            return;
        }
        if (!this.baseline) {
            this.messages.info('Aucune disposition de départ enregistrée pour cette session.');
            return;
        }
        this.busy = true;
        try {
            await this.restoreInner();
            this.activePreset = undefined;
        } finally {
            this.busy = false;
        }
    }

    private async moveBack(widget: Widget): Promise<void> {
        const placement = this.baseline?.placements.get(widget);
        if (!placement || !this.live(widget)) {
            return;
        }
        if (this.areaOf(widget) === placement.area) {
            // Même zone : seul l'ordre d'onglet peut avoir dérivé.
            if (placement.index >= 0) {
                const bar = this.shell.getTabBarFor(widget);
                if (bar && bar.titles[placement.index]?.owner !== widget) {
                    try {
                        bar.insertTab(placement.index, widget.title);
                    } catch {
                        // Index hors bornes après changements : tolérer.
                    }
                }
            }
            return;
        }
        const ref = this.live(placement.before) && this.areaOf(placement.before) === placement.area ? placement.before
            : this.live(placement.after) && this.areaOf(placement.after) === placement.area ? placement.after
            : undefined;
        await this.shell.addWidget(widget, ref
            ? { area: placement.area, mode: placement.before === ref ? 'tab-after' : 'tab-before', ref }
            : { area: placement.area });
    }

    private async restoreInner(): Promise<void> {
        const snapshot = this.baseline;
        if (!snapshot) {
            return;
        }
        this.unmaximize();

        // 1. Déplacements inverses, dans l'ordre inverse de leur capture.
        const entries = [...snapshot.placements.entries()].reverse();
        for (const [widget] of entries) {
            if (this.live(widget)) {
                await this.moveBack(widget);
            }
        }
        this.presetMoves.clear();

        // 2. Onglets sélectionnés à la capture, seulement s'ils sont restés
        // dans leur zone d'origine.
        for (const area of ['left', 'right'] as const) {
            const owner = snapshot.selected.get(area)?.find(w => this.live(w) && this.areaOf(w) === area);
            if (owner) {
                const handler = area === 'left' ? this.shell.leftPanelHandler : this.shell.rightPanelHandler;
                handler.tabBar.currentTitle = owner.title;
            }
        }
        for (const area of ['bottom', 'main'] as const) {
            for (const owner of (snapshot.selected.get(area) ?? [])) {
                if (this.live(owner) && this.areaOf(owner) === area) {
                    const bar = this.shell.getTabBarFor(owner);
                    if (bar && bar.currentTitle !== owner.title) {
                        bar.currentTitle = owner.title;
                    }
                }
            }
        }
        if (this.live(snapshot.main) && this.areaOf(snapshot.main) === 'main') {
            const bar = this.shell.getTabBarFor(snapshot.main);
            if (bar) {
                bar.currentTitle = snapshot.main.title;
            }
            await this.revealInGroup(snapshot.main);
        }

        // 3. Expansion d'origine des panneaux.
        for (const area of ['left', 'right', 'bottom'] as const) {
            const wanted = snapshot.expanded[area];
            if (wanted && !this.shell.isExpanded(area)) {
                this.shell.expandPanel(area);
            } else if (!wanted && this.shell.isExpanded(area)) {
                await this.shell.collapsePanel(area);
            }
        }

        await this.shell.pendingUpdates;

        // 4. État maximisé d'origine, en dernier.
        if (snapshot.maximized === 'main' && !this.shell.mainPanel.hasClass(MAXIMIZED_CLASS)) {
            this.shell.doToggleMaximized(this.shell.mainPanel);
        } else if (snapshot.maximized === 'bottom' && !this.shell.bottomPanel.hasClass(MAXIMIZED_CLASS)) {
            this.shell.doToggleMaximized(this.shell.bottomPanel);
        }

        // Restauration réussie : la base est consommée, le prochain preset
        // recapturera la disposition personnelle du moment.
        this.baseline = undefined;
    }
}
