/**
 * Catalogue local (whitelist) des commandes proposées par la palette
 * universelle : uniquement des identifiants GeoApp connus, jamais de chaîne
 * arbitraire stockée ou saisie.
 */
import { PRESETS, OPEN, RESTORE, presetCommand } from './workspace-presets';

export const UNIVERSAL_SEARCH_COMMAND_ID = 'geoapp.universalSearch.open';

export const UNIVERSAL_SEARCH_COMMANDS: { id: string; label: string; icon: string }[] = [
    { id: 'geoapp.map.toggle', label: 'Carte générale', icon: 'codicon-map' },
    { id: 'geoapp.mapManager.open', label: 'Mes cartes', icon: 'codicon-map' },
    { id: 'zones:open', label: 'Mes zones', icon: 'codicon-layers' },
    { id: 'geoapp.globalSearch.open', label: 'Recherche détaillée', icon: 'codicon-search' },
    { id: 'geoapp.archive.manager.open', label: 'Archives', icon: 'codicon-archive' },
    { id: 'plugins.openBrowser', label: 'Plugins', icon: 'codicon-extensions' },
    { id: 'alphabets.openList', label: 'Alphabets', icon: 'codicon-symbol-text' },
    { id: 'geoapp.calculator.open', label: 'Calculatrice', icon: 'codicon-symbol-operator' },
    { id: 'geoapp.ai.setup.open', label: 'Configurer l’IA', icon: 'codicon-sparkle' },
    { id: 'geoapp.tasks.open', label: 'Centre de tâches', icon: 'codicon-checklist' },
    { id: 'geoapp.outing.plan.open', label: 'Checklist de sortie', icon: 'codicon-checklist' },
    { id: 'geoapp.gpsVisits.open', label: 'Visites GPS', icon: 'codicon-location' },
    { id: 'geoapp.friends.open', label: 'Amis', icon: 'codicon-organization' },
    { id: 'formula-solver:open', label: 'Formules', icon: 'codicon-symbol-numeric' },
    { id: 'geoapp.documentation.open', label: 'Documentation', icon: 'codicon-book' },
    { id: OPEN, label: 'Espaces de travail', icon: 'codicon-layout' },
    ...PRESETS.map(p => ({ id: presetCommand(p.id), label: `Espace : ${p.label}`, icon: `codicon-${p.icon}` })),
    { id: RESTORE, label: 'Restaurer ma disposition', icon: 'codicon-discard' },
    { id: 'geoapp.tasks.probe', label: 'Tester la connexion au serveur', icon: 'codicon-plug' },
];
