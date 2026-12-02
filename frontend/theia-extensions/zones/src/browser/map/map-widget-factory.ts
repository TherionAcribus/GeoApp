import { injectable, inject } from '@theia/core/shared/inversify';
import { ApplicationShell } from '@theia/core/lib/browser';
import { MapWidget, MapContext } from './map-widget';
import { MapService } from './map-service';

/**
 * Service pour gérer les cartes contextuelles
 */
@injectable()
export class MapWidgetFactory {

    @inject(ApplicationShell)
    protected readonly shell!: ApplicationShell;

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
     * Ouvre ou crée une carte pour un contexte donné
     */
    async openMapForContext(context: MapContext, geocaches?: any[]): Promise<MapWidget> {
        const widgetId = this.generateWidgetId(context);
        
        
        // Vérifier si une carte pour ce contexte existe déjà
        let widget = this.shell.getWidgets('bottom').find(w => w.id === widgetId) as MapWidget;
        
        if (!widget) {
            
            if (!this.widgetCreator) {
                throw new Error('Widget creator not initialized. Call setWidgetCreator first.');
            }
            
            // ✅ Créer une nouvelle instance via le créateur
            widget = this.widgetCreator(context);
            
            
            // Ouvrir dans le bottom layer
            await this.shell.addWidget(widget, { area: 'bottom' });
        } else {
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
        
        // Activer le widget après avoir chargé les données
        this.shell.activateWidget(targetWidgetId);
        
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
        return this.shell.getWidgets('bottom').find(w => w.id === MapWidget.GPS_VISITS_ID) as MapWidget | undefined;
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
        return this.shell.getWidgets('bottom').some(w => w.id === MapWidget.FRIENDS_ID);
    }

    /**
     * Détermine le prochain numéro de carte libre disponible, en s'appuyant sur les
     * identifiants des cartes libres actuellement ouvertes (max + 1, ou 1).
     */
    private nextCustomMapNumber(): number {
        const prefix = 'geoapp-map-custom-';
        const numbers = this.shell.getWidgets('bottom')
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

