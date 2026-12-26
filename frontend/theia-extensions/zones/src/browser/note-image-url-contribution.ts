import { injectable, inject } from '@theia/core/shared/inversify';
import { FrontendApplicationContribution } from '@theia/core/lib/browser';

import { BackendApiClient } from './backend-api-client';
import { registerNoteImageUrlResolver } from './note-image-url';

/**
 * Enregistre la résolution des URLs d'images des notes vers l'origine du
 * backend — cf. `note-image-url.ts`. Suivre la préférence `apiBaseUrl` est
 * automatique : le client la lit déjà, on délègue à chaque appel plutôt que
 * de figer la valeur au démarrage.
 */
@injectable()
export class NoteImageUrlContribution implements FrontendApplicationContribution {

    @inject(BackendApiClient)
    protected readonly apiClient!: BackendApiClient;

    initialize(): void {
        registerNoteImageUrlResolver(url =>
            url.startsWith('/') ? `${this.apiClient.getBaseUrl()}${url}` : url
        );
    }
}
