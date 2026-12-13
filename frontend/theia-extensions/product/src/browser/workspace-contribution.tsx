/**
 * Espaces de travail GeoApp : commandes, sous-menu Vue, raccourcis, entrée de
 * barre d'état et sélecteur <dialog> natif.
 */

import * as React from 'react';
import { createRoot, Root } from 'react-dom/client';
import { inject, injectable } from '@theia/core/shared/inversify';
import { CommandContribution, CommandRegistry } from '@theia/core/lib/common/command';
import { MenuContribution, MenuModelRegistry } from '@theia/core/lib/common/menu';
import { CommonMenus } from '@theia/core/lib/browser/common-frontend-contribution';
import { KeybindingContribution, KeybindingRegistry } from '@theia/core/lib/browser/keybinding';
import { ApplicationShell, FrontendApplicationContribution } from '@theia/core/lib/browser';
import { StatusBar, StatusBarAlignment } from '@theia/core/lib/browser/status-bar/status-bar';
import { MessageService } from '@theia/core/lib/common/message-service';
import { PRESETS, PresetId, OPEN, RESTORE, presetCommand } from './workspace-presets';
import { WorkspaceLayout } from './workspace-layout';
import { WorkspacePicker } from './workspace-picker';
import '../../src/browser/style/workspaces.css';

const WORKSPACES_SUBMENU = [...CommonMenus.VIEW, 'workspaces'];

@injectable()
export class WorkspaceContribution implements FrontendApplicationContribution, CommandContribution, MenuContribution, KeybindingContribution {
    @inject(StatusBar) protected readonly statusBar!: StatusBar;
    @inject(ApplicationShell) protected readonly shell!: ApplicationShell;
    @inject(MessageService) protected readonly messages!: MessageService;
    @inject(WorkspaceLayout) protected readonly layout!: WorkspaceLayout;

    private active?: { dialog: HTMLDialogElement; root: Root };
    private narrow = false;
    private resizeHandler?: () => void;

    onStart(): void {
        this.narrow = window.innerWidth < 900;
        this.updateStatus();
        this.resizeHandler = () => {
            const narrow = window.innerWidth < 900;
            if (narrow !== this.narrow) {
                this.narrow = narrow;
                this.updateStatus();
            }
        };
        window.addEventListener('resize', this.resizeHandler);
    }

    onStop(): void {
        if (this.resizeHandler) {
            window.removeEventListener('resize', this.resizeHandler);
        }
        this.active?.dialog.close();
    }

    registerCommands(registry: CommandRegistry): void {
        registry.registerCommand({ id: OPEN, label: 'GeoApp : Espaces de travail' }, {
            execute: () => this.open(),
        });
        registry.registerCommand({ id: RESTORE, label: 'GeoApp : Restaurer ma disposition' }, {
            execute: () => this.restore(),
        });
        for (const preset of PRESETS) {
            registry.registerCommand(
                { id: presetCommand(preset.id), label: `Espace : ${preset.label}` },
                {
                    execute: () => this.apply(preset.id),
                    isToggled: () => this.layout.currentPreset === preset.id,
                }
            );
        }
    }

    registerMenus(registry: MenuModelRegistry): void {
        registry.registerSubmenu(WORKSPACES_SUBMENU, 'Espaces de travail');
        PRESETS.forEach((preset, index) => {
            registry.registerMenuAction(WORKSPACES_SUBMENU, {
                commandId: presetCommand(preset.id),
                order: String(index).padStart(2, '0'),
            });
        });
        registry.registerMenuAction(WORKSPACES_SUBMENU, {
            commandId: RESTORE,
            order: 'z_restore',
        });
    }

    registerKeybindings(registry: KeybindingRegistry): void {
        // Ctrl+Alt+W est pris par @theia/workspace ; AltGr+E envoie aussi
        // ctrl+alt (symbole €) : on prend Maj+W / Maj+R.
        registry.registerKeybinding({ command: OPEN, keybinding: 'ctrlcmd+alt+shift+w' });
        registry.registerKeybinding({ command: RESTORE, keybinding: 'ctrlcmd+alt+shift+r' });
    }

    private async apply(id: PresetId): Promise<void> {
        try {
            await this.layout.applyPreset(id);
            this.updateStatus();
        } catch (error) {
            this.messages.error('Espace de travail : ' + ((error as Error)?.message ?? `${error}`));
        }
    }

    private async restore(): Promise<void> {
        try {
            await this.layout.restore();
            this.updateStatus();
        } catch (error) {
            this.messages.error('Restauration de la disposition : ' + ((error as Error)?.message ?? `${error}`));
        }
    }

    private updateStatus(): void {
        const preset = this.layout.currentPreset && PRESETS.find(p => p.id === this.layout.currentPreset);
        const label = preset ? preset.label : 'Espaces';
        void this.statusBar.setElement('geoapp-workspace-status', {
            alignment: StatusBarAlignment.LEFT,
            priority: 95,
            text: this.narrow ? '$(layout)' : `$(layout) ${label}`,
            tooltip: 'Espaces de travail — Ctrl+Alt+Maj+W pour choisir · Ctrl+Alt+Maj+R pour restaurer',
            command: OPEN,
            className: 'geoapp-status-workspace',
            accessibilityInformation: {
                label: `Espaces de travail${preset ? `, espace actif : ${preset.label}` : ''} — activer pour choisir`,
                role: 'button'
            },
        });
    }

    /** Après application : rendre le focus au panneau central visible. */
    private focusMain(): void {
        const widget = this.shell.getWidgets('main').find(w => w.isVisible);
        if (widget && !widget.node.contains(document.activeElement)) {
            widget.node.focus({ preventScroll: true });
        }
    }

    /* ---------------- sélecteur ---------------- */

    protected open(): void {
        if (this.active?.dialog.open) {
            this.active.dialog.querySelector('button')?.focus();
            return;
        }

        const opener = document.activeElement instanceof HTMLElement ? document.activeElement : undefined;
        const dialog = document.createElement('dialog');
        dialog.className = 'geoapp-ws-dialog';
        dialog.setAttribute('aria-label', 'Espaces de travail');
        document.body.appendChild(dialog);
        const root = createRoot(dialog);
        this.active = { dialog, root };

        const restoreFocus = (): void => {
            requestAnimationFrame(() => opener?.focus({ preventScroll: true }));
        };

        let cleaned = false;
        const cleanup = (): void => {
            if (cleaned) {
                return;
            }
            cleaned = true;
            if (this.active?.dialog === dialog) {
                this.active = undefined;
            }
            window.removeEventListener('keydown', keydownGuard, true);
            setTimeout(() => {
                root.unmount();
                dialog.remove();
            }, 0);
        };

        const dismiss = (): void => {
            dialog.close();
            restoreFocus();
        };

        dialog.addEventListener('cancel', () => {
            cleanup();
            restoreFocus();
        });
        dialog.addEventListener('close', () => cleanup());
        dialog.addEventListener('click', event => {
            if (event.target === dialog) {
                dialog.close();
            }
        });

        // Theia écoute keydown en capture sur document et peut consommer Escape
        // avant le 'cancel' natif : intercepter en amont (window).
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
            <WorkspacePicker
                current={this.layout.currentPreset}
                hasBaseline={this.layout.hasBaseline}
                onChoose={id => {
                    // Fermer AVANT de déplacer les widgets.
                    dialog.close();
                    void this.apply(id).finally(() => this.focusMain());
                }}
                onRestore={() => {
                    dialog.close();
                    void this.restore().finally(() => this.focusMain());
                }}
                onDismiss={dismiss}
            />
        );
    }
}
