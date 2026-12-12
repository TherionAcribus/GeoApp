import { injectable, inject } from '@theia/core/shared/inversify';
import { ApplicationShell, WidgetManager } from '@theia/core/lib/browser';
import { MapWidget, MapContext } from './map-widget';
import { preferredMapArea } from './map-placement';
import { MapService } from './map-service';

/**
 * Service pour gérer les cartes contextuelles
 */
@injectable()
export class MapWidgetFactory {

    @inject(ApplicationShell)
    protected readonly shell!: ApplicationShell;

    @inject(WidgetManager)
    private widgetManager!: WidgetManager;

    @inject(MapService)
    protected readonly mapService!: MapService;
    
    // Référence à la fonction de création de widget (sera injectée par le module)
    private widgetCreator?: (context?: MapContext) => MapWidget;

    /**
     * Configure le créateur de widget (appelé par le module)
     */
    setWidgetCreator(creator: (context?: MapContext) => MapWidget): void {
        this.widgetCreator = creator;
    }

    /**
     * Toutes les cartes ouvertes, qu'elles soient dans la zone principale ou le
     * panneau inférieur (une carte déplacée à la main reste retrouvée).
     */
    getOpenMaps(): MapWidget[] {
        return [...this.shell.getWidgets('main'), ...this.shell.getWidgets('bottom')]
            .filter((w): w is MapWidget => w instanceof MapWidget);
    }

    findMap(id: string): MapWidget | undefined {
        return this.getOpenMaps().find(w => w.id === id);
    }

    /**
     * Ouvre ou crée une carte pour un contexte donné
     */
    async openMapForContext(context: MapContext, geocaches?: any[]): Promise<MapWidget> {
        const widgetId = this.generateWidgetId(context);

        // Vérifier si une carte pour ce contexte existe déjà (zone principale
        // ou panneau inférieur : une carte déplacée à la main est réutilisée).
        let widget = this.findMap(widgetId);

        // Une carte de zone déjà dans la zone principale se rafraîchit en
        // arrière-plan : on ne vole pas le focus au tableau de géocaches.
        const refreshInMain = context.type === 'zone' && widget !== undefined && this.shell.getAreaFor(widget) === 'main';

        if (!widget) {
            if (context.type === 'general') {
                // Via le WidgetManager pour préserver la restauration de la carte.
                widget = await this.widgetManager.getOrCreateWidget<MapWidget>(MapWidget.ID);
            } else {
                if (!this.widgetCreator) {
                    throw new Error('Widget creator not initialized. Call setWidgetCreator first.');
                }
                // Créer une nouvelle instance via le créateur
                widget = this.widgetCreator(context);
            }

            // Ajouter seulement s'il n'est pas déjà attaché
            if (!this.shell.getAreaFor(widget)) {
                await this.shell.addWidget(widget, { area: preferredMapArea(context.type) });
            }
        }

        const targetWidgetId = widget.id;

        // Charger les géocaches si fournies. Une liste vide est significative (zone
        // vide, ou dont les caches viennent d'être supprimées) : elle vide la carte.
        // Ne pas passer de liste du tout (carte libre, carte générale) laisse en
        // revanche le contenu existant intact.
        if (geocaches) {
            // Si le widget existe déjà, charger immédiatement
            if (widget.isAttached) {
                widget.loadGeocaches(geocaches);
            } else {
                // Sinon, attendre que la carte soit initialisée
                setTimeout(() => {
                    widget.loadGeocaches(geocaches);
                }, 300);
            }
        }

        // Activer le widget après avoir chargé les données, sauf
        // rafraîchissement d'une carte de zone déjà en zone principale.
        if (!refreshInMain) {
            await this.shell.activateWidget(targetWidgetId);
        }

        return widget;
    }

    /**
     * Ouvre une carte pour une zone
     */
    async openMapForZone(zoneId: number, zoneName: string, geocaches: any[]): Promise<MapWidget> {
        return this.openMapForContext({
            type: 'zone',
            id: zoneId,
            zoneId,
            label: `Zone: ${zoneName}`
        }, geocaches);
    }

    /**
     * Ouvre une carte pour une géocache
     */
    async openMapForGeocache(geocacheId: number, gcCode: string, geocacheData: any): Promise<MapWidget> {
        // Préparer les données : la géocache + ses waypoints
        const geocaches = [geocacheData];

        const widget = await this.openMapForContext({
            type: 'geocache',
            id: geocacheId,
            label: `Géocache: ${gcCode}`
        }, geocaches);

        // La sélection automatique sera faite dans loadGeocaches() du widget

        return widget;
    }

    /**
     * Ouvre une carte générale
     */
    async openGeneralMap(geocaches?: any[]): Promise<MapWidget> {
        return this.openMapForContext({
            type: 'general',
            label: 'Carte Générale'
        }, geocaches);
    }

    /**
     * Crée et ouvre une nouvelle carte libre (vierge), indépendante des zones et
     * géocaches. Chaque appel crée une carte distincte, nommée automatiquement
     * (« Carte 1 », « Carte 2 », …) selon les cartes libres déjà ouvertes.
     */
    async openCustomMap(geocaches?: any[]): Promise<MapWidget> {
        const number = this.nextCustomMapNumber();
        return this.openMapForContext({
            type: 'custom',
            id: number,
            label: `Carte ${number}`
        }, geocaches);
    }

    /**
     * Ouvre — ou recharge — la carte des découvertes des amis.
     *
     * Son identifiant est fixe : rappeler cette méthode après un changement de
     * filtre recharge les points dans le **même** onglet, au lieu d'empiler les
     * cartes comme le ferait `openCustomMap()`.
     */
    async openFriendsMap(points: any[]): Promise<MapWidget> {
        return this.openMapForContext({
            type: 'friends',
            label: 'Carte des amis'
        }, points);
    }

    /**
     * Ouvre — ou recharge en place — la carte des visites GPS (panneau des cartes),
     * avec les tracés des jours affichés.
     */
    async openGpsVisitsMap(points: any[], trackLines: Array<Array<[number, number]>>): Promise<MapWidget> {
        const widget = await this.openMapForContext({ type: 'gps-visits', label: 'Carte des visites GPS' }, points);
        widget.setTrackLines(trackLines);
        return widget;
    }

    /** La carte des visites GPS, si elle est ouverte. */
    findGpsVisitsMap(): MapWidget | undefined {
        return this.findMap(MapWidget.GPS_VISITS_ID);
    }

    /**
     * Ouvre — ou recharge en place — la carte d'exécution batch de plugins.
     * Identifiant fixe : relancer un batch remplace les points dans le même
     * onglet au lieu d'empiler les cartes.
     */
    async openBatchMap(geocaches: any[]): Promise<MapWidget> {
        const label = `Carte Batch (${geocaches.length} géocaches)`;
        const widget = await this.openMapForContext({ type: 'batch', label }, geocaches);
        // La carte est rechargée en place : son libellé (créé une fois) suit le
        // nombre de géocaches du dernier batch.
        if (widget.title.label !== label) {
            widget.title.label = label;
            widget.title.caption = `Carte - ${label}`;
        }
        return widget;
    }

    /**
     * Indique si la carte des amis est actuellement ouverte. Permet au widget
     * d'activité de ne recharger les points que si quelqu'un les regarde, sans
     * rouvrir un onglet que l'utilisateur vient de fermer.
     */
    isFriendsMapOpen(): boolean {
        return this.findMap(MapWidget.FRIENDS_ID) !== undefined;
    }

    /**
     * Détermine le prochain numéro de carte libre disponible, en s'appuyant sur les
     * identifiants des cartes libres actuellement ouvertes (max + 1, ou 1).
     */
    private nextCustomMapNumber(): number {
        const prefix = 'geoapp-map-custom-';
        const numbers = this.getOpenMaps()
            .filter(w => w.id.startsWith(prefix))
            .map(w => parseInt(w.id.substring(prefix.length), 10))
            .filter(n => Number.isFinite(n));
        return numbers.length > 0 ? Math.max(...numbers) + 1 : 1;
    }

    /**
     * Génère un ID de widget unique basé sur le contexte
     */
    private generateWidgetId(context: MapContext): string {
        switch (context.type) {
            case 'zone':
                return `geoapp-map-zone-${context.id}`;
            case 'geocache':
                return `geoapp-map-geocache-${context.id}`;
            case 'custom':
                return `geoapp-map-custom-${context.id}`;
            case 'friends':
                return MapWidget.FRIENDS_ID;
            case 'gps-visits':
                return MapWidget.GPS_VISITS_ID;
            case 'batch':
                return MapWidget.BATCH_ID;
            default:
                return MapWidget.ID;
        }
    }

}

