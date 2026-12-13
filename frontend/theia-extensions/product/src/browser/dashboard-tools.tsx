import * as React from 'react';
import { CommandService } from '@theia/core/lib/common';
import { Button, IconButton, SearchInput } from 'geoapp-ui';
import type { BackendApiClient } from 'theia-ide-zones-ext/lib/browser/backend-api-client';
import { useDashboardList } from './dashboard-list';

const BUILTIN_TOOLS = [
    ['plugins.openBrowser', 'Plugins', 'extensions'],
    ['alphabets.openList', 'Alphabets', 'symbol-text'],
    ['geoapp.calculator.open', 'Calculatrice', 'symbol-operator'],
    ['geoapp.documentation.open', 'Documentation', 'book'],
    ['formula-solver:open', 'Formules', 'symbol-numeric'],
    ['geoapp.gpsVisits.open', 'Visites GPS', 'location'],
    ['geoapp.archive.manager.open', 'Archives', 'archive'],
    ['geoapp.friends.open', 'Amis', 'organization']
] as const;

type ToolKey = string; // commandId intégré, ou `plugin:<nom>`
const DEFAULT_TOOL_KEYS: ToolKey[] = BUILTIN_TOOLS.slice(0, 4).map(([id]) => id);
const BUILTIN_IDS = new Set<string>(BUILTIN_TOOLS.map(([id]) => id));

function toolsStorageKey(base: string): string {
    return `geoapp.tools.v1:${base.replace(/\/+$/, '')}`;
}

/**
 * Favoris lus dans localStorage. Seules les clés de la liste blanche passent
 * (commandes intégrées ou `plugin:<nom>` non vide) — jamais d'exécution
 * d'identifiant arbitraire stocké. Les favoris plugin ne sont JAMAIS filtrés
 * ici : un plugin indisponible reste visible, marqué « indisponible ».
 */
function readTools(base: string): ToolKey[] {
    try {
        const raw = localStorage.getItem(toolsStorageKey(base));
        if (raw === null) {
            return DEFAULT_TOOL_KEYS;
        }
        const parsed: unknown = JSON.parse(raw);
        if (!Array.isArray(parsed)) {
            return DEFAULT_TOOL_KEYS;
        }
        const seen = new Set<string>();
        const keys: ToolKey[] = [];
        for (const value of parsed) {
            const valid = typeof value === 'string'
                && (BUILTIN_IDS.has(value)
                    || (value.startsWith('plugin:') && value.slice('plugin:'.length).trim().length > 0))
                && !seen.has(value);
            if (valid) {
                seen.add(value);
                keys.push(value);
            }
        }
        return keys;
    } catch {
        return DEFAULT_TOOL_KEYS;
    }
}

function writeTools(base: string, keys: ToolKey[]): void {
    try {
        localStorage.setItem(toolsStorageKey(base), JSON.stringify(keys));
    } catch {
        // Stockage indisponible : les favoris restent en session.
    }
}

export interface DashboardToolsProps {
    api: BackendApiClient;
    /** Base normalisée du backend, scope des favoris. */
    base: string;
    commands: CommandService;
}

/** Section « Mes outils favoris » : favoris locaux + personnalisation à la demande. */
export const DashboardTools: React.FC<DashboardToolsProps> = ({ api, base, commands }) => {
    const [toolKeys, setToolKeys] = React.useState<ToolKey[]>(() => readTools(base));
    const [customizeOpen, setCustomizeOpen] = React.useState(false);
    const customizeId = React.useId();
    const customizeTrigger = React.useRef<HTMLButtonElement>(null);
    const closeCustomize = (): void => {
        setCustomizeOpen(false);
        customizeTrigger.current?.focus({ preventScroll: true });
    };
    const focusCustomizeFilter = React.useCallback((node: HTMLInputElement | null) => node?.focus(), []);
    const [pluginFilter, setPluginFilter] = React.useState('');

    // Backend changé : relire les favoris du nouveau scope.
    React.useEffect(() => {
        setToolKeys(readTools(base));
    }, [base]);

    // Plugins actifs : rechargés à chaque ouverture du panneau (enabled=false
    // tant qu'il est fermé ; l'échec n'affecte pas les outils intégrés).
    const fetchPlugins = React.useCallback(
        () => api.requestJson<{ plugins: { name: string }[] }>('/api/plugins?enabled=true')
            .then(result => result.plugins || []),
        [api]
    );
    const [pluginList, retryPlugins] = useDashboardList(fetchPlugins, 0, customizeOpen);
    const availablePlugins = React.useMemo(
        () => new Set(pluginList.items.map(p => p.name)),
        [pluginList.items]
    );

    const toggleTool = (key: ToolKey): void => {
        setToolKeys(prev => {
            const next = prev.includes(key) ? prev.filter(k => k !== key) : [...prev, key];
            writeTools(base, next);
            return next;
        });
    };

    const restoreDefaults = (): void => {
        setToolKeys(DEFAULT_TOOL_KEYS);
        writeTools(base, DEFAULT_TOOL_KEYS);
    };

    const resolvedTools = toolKeys.map(key => {
        if (BUILTIN_IDS.has(key)) {
            const entry = BUILTIN_TOOLS.find(([id]) => id === key);
            return entry
                ? { key, label: entry[1], icon: entry[2], commandId: key, pluginName: undefined, available: true }
                : undefined;
        }
        const name = key.slice('plugin:'.length);
        const available = pluginList.status !== 'ready' || availablePlugins.has(name);
        return { key, label: name, icon: 'extensions', commandId: undefined, pluginName: name, available };
    }).filter((tool): tool is NonNullable<typeof tool> => tool !== undefined);

    const runTool = (tool: NonNullable<(typeof resolvedTools)[number]>): void => {
        if (tool.commandId) {
            commands.executeCommand(tool.commandId);
        } else if (tool.pluginName && tool.available) {
            window.dispatchEvent(new CustomEvent('geoapp-open-plugin', { detail: { pluginName: tool.pluginName } }));
        }
    };

    const filter = pluginFilter.toLowerCase();
    const builtinRows = BUILTIN_TOOLS.filter(([, label]) => label.toLowerCase().includes(filter));
    const pluginRows = pluginList.status === 'ready'
        ? pluginList.items.filter(p => p.name.toLowerCase().includes(filter))
        : [];

    return (
        <section className='geoapp-welcome-section' aria-labelledby='geoapp-welcome-tools'>
            <div className='geoapp-welcome-section-head'>
                <h2 id='geoapp-welcome-tools' className='geoapp-welcome-section-title'><span aria-hidden='true' className='codicon codicon-tools geoapp-welcome-section-icon' />Mes outils favoris</h2>
                <Button variant='ghost' ref={customizeTrigger} aria-expanded={customizeOpen} aria-controls={customizeOpen ? customizeId : undefined} onClick={() => setCustomizeOpen(!customizeOpen)}>Personnaliser</Button>
            </div>
            {resolvedTools.length === 0 ? (
                <p className='geoapp-welcome-muted'>
                    Aucun outil favori — <button type='button' className='geoapp-welcome-linklike' onClick={restoreDefaults}>restaurer les défauts</button>.
                </p>
            ) : (
                <ul className='geoapp-welcome-list geoapp-welcome-tools'>
                    {resolvedTools.map(tool => (
                        <li key={tool.key}>
                            <button
                                type='button'
                                className='geoapp-welcome-row'
                                onClick={() => runTool(tool)}
                                title={tool.available ? tool.label : `${tool.label} (indisponible)`}
                                disabled={!tool.available}
                            >
                                <span className={`codicon codicon-${tool.icon} geoapp-welcome-row-icon`} aria-hidden='true' />
                                <span className='geoapp-welcome-row-name'>{tool.label}</span>
                                {!tool.available && <span className='geoapp-welcome-row-meta'>indisponible</span>}
                            </button>
                        </li>
                    ))}
                </ul>
            )}
            {customizeOpen && (
                <div
                    className='geoapp-welcome-customize'
                    role='group'
                    aria-label='Personnaliser les outils'
                    id={customizeId}
                    onKeyDown={e => {
                        if (e.key === 'Escape') {
                            e.preventDefault();
                            e.stopPropagation();
                            closeCustomize();
                        }
                    }}
                >
                    <div className='geoapp-welcome-customize-search'>
                        <SearchInput
                            ref={focusCustomizeFilter}
                            label='Filtrer les outils'
                            className='geoapp-welcome-customize-filter'
                            placeholder='Filtrer…'
                            value={pluginFilter}
                            onChange={e => setPluginFilter(e.target.value)}
                        />
                        <IconButton icon='codicon-close' label='Fermer la personnalisation' onClick={closeCustomize} />
                    </div>
                    <div className='geoapp-welcome-customize-list'>
                        {builtinRows.map(([id, label]) => (
                            <label key={id} className='geoapp-welcome-customize-row'>
                                <input type='checkbox' checked={toolKeys.includes(id)} onChange={() => toggleTool(id)} />
                                <span>{label}</span>
                            </label>
                        ))}
                        {pluginRows.map(plugin => {
                            const key = `plugin:${plugin.name}`;
                            return (
                                <label key={key} className='geoapp-welcome-customize-row'>
                                    <input type='checkbox' checked={toolKeys.includes(key)} onChange={() => toggleTool(key)} />
                                    <span>{plugin.name}</span>
                                </label>
                            );
                        })}
                        {pluginList.status === 'loading' && <p className='geoapp-welcome-muted'>Chargement des plugins…</p>}
                        {pluginList.status === 'error' && (
                            <p className='geoapp-welcome-inline-error' role='status'>
                                <span>Plugins indisponibles — les outils intégrés restent personnalisables.</span>
                                <Button variant='ghost' onClick={retryPlugins}>Réessayer</Button>
                            </p>
                        )}
                        {/* Favoris plugin absents de la liste renvoyée : proposés
                            pour pouvoir les décocher (le favori n'est jamais
                            supprimé silencieusement). */}
                        {toolKeys
                            .filter(k => k.startsWith('plugin:'))
                            .map(k => k.slice('plugin:'.length))
                            .filter(name => !availablePlugins.has(name) && name.toLowerCase().includes(filter))
                            .map(name => (
                                <label key={`missing-${name}`} className='geoapp-welcome-customize-row geoapp-welcome-customize-row--missing'>
                                    <input type='checkbox' checked onChange={() => toggleTool(`plugin:${name}`)} />
                                    <span>{name} <em>(indisponible)</em></span>
                                </label>
                            ))}
                    </div>
                    <Button variant='ghost' onClick={restoreDefaults}>Restaurer les défauts</Button>
                </div>
            )}
        </section>
    );
};
