/**
 * Espaces de travail GeoApp : presets de disposition en un clic.
 */

export const PRESETS = [
    { id: 'explore', label: 'Exploration', icon: 'map', description: 'Carte générale, zones et cartes ouvertes.' },
    { id: 'solve', label: 'Résolution', icon: 'tools', description: 'Fiche, plugins, alphabets et calculatrice.' },
    { id: 'ai', label: 'Analyse IA', icon: 'sparkle', description: 'Fiche et conversation IA côte à côte.' },
    { id: 'outing', label: 'Préparation de sortie', icon: 'checklist', description: 'Tableau, carte, checklist et amis.' },
    { id: 'data', label: 'Gestion des données', icon: 'table', description: 'Tableau étendu, zones et tâches.' },
    { id: 'focus', label: 'Concentration', icon: 'screen-full', description: 'Agrandir l’espace central sans fermer les autres panneaux.' },
] as const;

export type PresetId = typeof PRESETS[number]['id'];

export const OPEN = 'geoapp.workspace.open';
export const RESTORE = 'geoapp.workspace.restore';
export const presetCommand = (id: PresetId): string => `geoapp.workspace.${id}`;
