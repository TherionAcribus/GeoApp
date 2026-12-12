/********************************************************************************
 * GeoApp — compléments de traduction française pour les libellés
 * absents du pack de langue VS Code utilisé par Theia.
 ********************************************************************************/

import { ContainerModule } from '@theia/core/shared/inversify';
import { LocalizationContribution, LocalizationRegistry } from '@theia/core/lib/node/i18n/localization-contribution';
import { nls } from '@theia/core/lib/common/nls';

const FRENCH_OVERRIDES: Record<string, string> = {
    'File': 'Fichier',
    'Edit': 'Édition',
    'View': 'Affichage',
    'Help': 'Aide',
    'Welcome': 'Accueil',
    'Show welcome page on startup': 'Afficher l’accueil au démarrage',
    'Undo': 'Annuler',
    'Redo': 'Rétablir',
    'Cut': 'Couper',
    'Copy': 'Copier',
    'Paste': 'Coller',
    'Select All': 'Tout sélectionner',
    'Find': 'Rechercher',
    'Replace': 'Remplacer',
    'Preferences': 'Préférences',
    'Appearance': 'Apparence',
    'About': 'À propos',
    'Open...': 'Ouvrir…',
    'Save': 'Enregistrer',
    'Save As...': 'Enregistrer sous…',
    'Close': 'Fermer',
    'Close All': 'Tout fermer',
    'Command Palette...': 'Palette de commandes…',
};

export default new ContainerModule(bind => {
    bind(LocalizationContribution).toConstantValue({
        async registerLocalizations(registry: LocalizationRegistry): Promise<void> {
            const translations: Record<string, string> = {};
            for (const [label, fr] of Object.entries(FRENCH_OVERRIDES)) {
                const key = nls.getDefaultKey(label);
                if (key) {
                    translations[key] = fr;
                }
            }
            // Les packs Theia ne sont pas marqués `languagePack` : sans ce drapeau,
            // le préchargement i18n ignore la langue et retombe sur l'anglais.
            registry.registerLocalizationFromRequire({
                languageId: 'fr',
                languageName: 'French',
                localizedLanguageName: 'Français',
                languagePack: true,
            }, translations);
        }
    });
});
