import { injectable, inject } from '@theia/core/shared/inversify';
import { FrontendApplicationContribution } from '@theia/core/lib/browser';
import { MessageService } from '@theia/core';

import { BackendApiClient } from './backend-api-client';
import { GeocacheDetailsService } from './geocache-details-service';
import { describeRetryOutcomes } from './auto-push-report';

/**
 * Retry des envois automatiques de coordonnées corrigées en échec au
 * démarrage de l'application.
 *
 * Le backend n'est pas forcément joignable tout de suite (processus en cours
 * de démarrage) : le sweep part quand la connectivité passe à « joignable »,
 * une seule fois par transition — pas de rafale si la connectivité flappe.
 */
@injectable()
export class PendingCoordinatePushStartupContribution implements FrontendApplicationContribution {

    @inject(BackendApiClient)
    protected readonly apiClient!: BackendApiClient;

    @inject(GeocacheDetailsService)
    protected readonly geocacheDetailsService!: GeocacheDetailsService;

    @inject(MessageService)
    protected readonly messages!: MessageService;

    protected sweepDone = false;

    initialize(): void {
        // Le backend n'est pas forcément joignable tout de suite (processus en
        // cours de démarrage) — deux voies de déclenchement, la première qui
        // aboutit gagne : la transition de connectivité vers « joignable », et
        // un essai différé au cas où le backend serait joignable dès le départ
        // (aucune transition n'a alors lieu). Un échec réseau ne verrouille
        // rien : la prochaine occasion rejoue.
        this.apiClient.onDidChangeConnectivity(reachable => {
            if (reachable) {
                void this.sweep();
            }
        });
        setTimeout(() => void this.sweep(), 5000);
    }

    protected async sweep(): Promise<void> {
        if (this.sweepDone) {
            return;
        }
        try {
            const response = await this.geocacheDetailsService.retryPendingCoordinatePushes();
            // Le backend a répondu : le sweep de démarrage a eu lieu, succès
            // ou échecs de push inclus — les échecs restants relèvent du retry
            // à l'ouverture des fiches ou du prochain lancement.
            this.sweepDone = true;
            for (const message of describeRetryOutcomes(response?.outcomes ?? [])) {
                if (message.kind === 'info') {
                    this.messages.info(message.text);
                } else {
                    this.messages.warn(message.text);
                }
            }
        } catch (error) {
            // Silencieux volontairement : le backend n'était pas prêt.
            console.error('[PendingPushStartup] sweep error', error);
        }
    }
}
