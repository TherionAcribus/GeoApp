/**
 * Contribution de la palette universelle GeoApp : commande
 * `geoapp.universalSearch.open` + raccourci Ctrl+Alt+K, ouverture d'un
 * `<dialog>` natif modal monté en React (hors arbre Theia).
 */

import * as React from 'react';
import { createRoot, Root } from 'react-dom/client';
import { inject, injectable } from '@theia/core/shared/inversify';
import { CommandContribution, CommandRegistry, CommandService } from '@theia/core/lib/common/command';
import { KeybindingContribution, KeybindingRegistry } from '@theia/core/lib/browser/keybinding';
import { ApplicationShell } from '@theia/core/lib/browser';
import { PreferenceService } from '@theia/core/lib/common/preferences/preference-service';
import { MessageService } from '@theia/core/lib/common/message-service';
import { BackendApiClient } from 'theia-ide-zones-ext/lib/browser/backend-api-client';
import { ZoneTabsManager } from 'theia-ide-zones-ext/lib/browser/zone-tabs-manager';
import { GeocacheTabsManager } from 'theia-ide-zones-ext/lib/browser/geocache-tabs-manager';
import { MapWidgetFactory } from 'theia-ide-zones-ext/lib/browser/map/map-widget-factory';
import { UniversalSearch } from './universal-search';
import { UNIVERSAL_SEARCH_COMMAND_ID } from './universal-commands';
import '../../src/browser/style/universal-search.css';


@injectable()
export class UniversalSearchContribution implements CommandContribution, KeybindingContribution {

    @inject(BackendApiClient) protected readonly api: BackendApiClient;
    @inject(ZoneTabsManager) protected readonly zoneTabs: ZoneTabsManager;
    @inject(GeocacheTabsManager) protected readonly cacheTabs: GeocacheTabsManager;
    @inject(MapWidgetFactory) protected readonly mapFactory: MapWidgetFactory;
    @inject(PreferenceService) protected readonly preferences: PreferenceService;
    @inject(CommandService) protected readonly commands: CommandService;
    @inject(ApplicationShell) protected readonly shell: ApplicationShell;
    @inject(MessageService) protected readonly messages: MessageService;

    private active?: { dialog: HTMLDialogElement; root: Root };

    registerCommands(registry: CommandRegistry): void {
        registry.registerCommand(
            { id: UNIVERSAL_SEARCH_COMMAND_ID, label: 'GeoApp : Recherche universelle' },
            { execute: () => this.open() }
        );
    }

    registerKeybindings(registry: KeybindingRegistry): void {
        registry.registerKeybinding({
            command: UNIVERSAL_SEARCH_COMMAND_ID,
            keybinding: 'ctrlcmd+alt+k'
        });
    }

    protected open(): void {
        if (this.active?.dialog.open) {
            this.active.dialog.querySelector('input')?.focus();
            return;
        }

        const opener = document.activeElement instanceof HTMLElement ? document.activeElement : undefined;
        const dialog = document.createElement('dialog');
        dialog.className = 'geoapp-universal-search-dialog';
        dialog.setAttribute('aria-label', 'Recherche universelle');
        document.body.appendChild(dialog);
        const root = createRoot(dialog);
        this.active = { dialog, root };

        let cleaned = false;
        const cleanup = (): void => {
            if (cleaned) {
                return;
            }
            cleaned = true;
            if (this.active?.dialog === dialog) {
                this.active = undefined;
            }
            // Démonter hors du cycle React courant.
            window.removeEventListener('keydown', keydownGuard, true);
            setTimeout(() => {
                root.unmount();
                dialog.remove();
            }, 0);
        };

        dialog.addEventListener('cancel', () => {
            cleanup();
            restoreFocus();
        });
        dialog.addEventListener('close', () => cleanup());
        dialog.addEventListener('click', event => {
            // Clic sur le fond (le dialog lui-même, hors de son contenu) : fermer.
            if (event.target === dialog) {
                dialog.close();
            }
        });

        const restoreFocus = (): void => {
            // Après fermeture + démontage du dialog (Theia peut reprendre le
            // focus en tâche asynchrone) : restaurer en dernier.
            requestAnimationFrame(() => opener?.focus({ preventScroll: true }));
        };

        const dismiss = (): void => {
            dialog.close();
            restoreFocus();
        };

        const onAction = (action: () => unknown): void => {
            // Fermer AVANT l'action pour ne pas voler le focus au widget ouvert.
            dialog.close();
            Promise.resolve()
                .then(action)
                .catch(error => this.messages.error((error as Error)?.message ?? `${error}`));
        };

        // Theia écoute keydown en capture sur document et peut consommer Escape
        // avant le 'cancel' natif du dialog : intercepter en amont (window).
        const keydownGuard = (event: KeyboardEvent): void => {
            if (event.key === 'Escape' && dialog.open && !event.isComposing) {
                event.preventDefault();
                event.stopImmediatePropagation();
                dismiss();
            }
        };
        window.addEventListener('keydown', keydownGuard, true);

        dialog.showModal();
        root.render(
            <UniversalSearch
                api={this.api}
                zoneTabs={this.zoneTabs}
                cacheTabs={this.cacheTabs}
                mapFactory={this.mapFactory}
                preferences={this.preferences}
                commands={this.commands}
                shell={this.shell}
                onAction={onAction}
                onDismiss={dismiss}
            />
        );
    }
}
