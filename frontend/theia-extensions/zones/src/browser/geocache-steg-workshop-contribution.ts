// Ouvre l'atelier stégano depuis l'événement global `open-geocache-steg-workshop`
// (émis par la galerie). Un onglet par image : le WidgetManager réutilise le
// widget existant quand les options (identifiant de l'image) sont les mêmes.

import { inject, injectable } from '@theia/core/shared/inversify';
import { ApplicationShell, FrontendApplication, FrontendApplicationContribution } from '@theia/core/lib/browser';
import { WidgetManager } from '@theia/core/lib/browser/widget-manager';
import { GeocacheStegWorkshopWidget, StegWorkshopContext } from './geocache-steg-workshop-widget';

export const OPEN_STEG_WORKSHOP_EVENT = 'open-geocache-steg-workshop';

@injectable()
export class GeocacheStegWorkshopContribution implements FrontendApplicationContribution {

    @inject(WidgetManager)
    protected readonly widgetManager: WidgetManager;

    @inject(ApplicationShell)
    protected readonly shell: ApplicationShell;

    onStart(_app: FrontendApplication): void {
        if (typeof window === 'undefined') {
            return;
        }
        window.addEventListener(OPEN_STEG_WORKSHOP_EVENT, (event: Event) => {
            const detail = (event as CustomEvent<StegWorkshopContext>).detail;
            if (!detail || !detail.imageId || !detail.geocacheId) {
                return;
            }
            void this.open(detail);
        });
    }

    async open(context: StegWorkshopContext): Promise<void> {
        const widget = await this.widgetManager.getOrCreateWidget<GeocacheStegWorkshopWidget>(
            GeocacheStegWorkshopWidget.ID,
            { imageId: context.imageId },
        );
        widget.setContext(context);
        if (!widget.isAttached) {
            this.shell.addWidget(widget, { area: 'main' });
        }
        await this.shell.activateWidget(widget.id);
    }
}
