/**
 * Palette universelle GeoApp (Ctrl+Alt+K) : navigation par code GC, zone,
 * outil, coordonnées ou adresse. Le géocodage externe n'est jamais lancé à la
 * frappe — uniquement sur action explicite (ligne « Chercher en ligne »).
 */

import * as React from 'react';
import { SearchInput, IconButton } from 'geoapp-ui';
import type { CommandService } from '@theia/core/lib/common';
import type { ApplicationShell } from '@theia/core/lib/browser';
import type { PreferenceService } from '@theia/core/lib/common/preferences/preference-service';
import type { BackendApiClient } from 'theia-ide-zones-ext/lib/browser/backend-api-client';
import type { ZoneTabsManager } from 'theia-ide-zones-ext/lib/browser/zone-tabs-manager';
import type { GeocacheTabsManager } from 'theia-ide-zones-ext/lib/browser/geocache-tabs-manager';
import type { MapWidgetFactory } from 'theia-ide-zones-ext/lib/browser/map/map-widget-factory';
import type { MapSearchTarget } from 'theia-ide-zones-ext/lib/browser/map/map-geocoding';
import { geocodeAddress } from 'theia-ide-zones-ext/lib/browser/map/map-geocoding';
import { readHistory } from 'theia-ide-zones-ext/lib/browser/dashboard-history';
import { normalizeQuery, parsePosition } from './universal-query';
import { UNIVERSAL_SEARCH_COMMANDS } from './universal-commands';

export interface UniversalSearchProps {
    api: BackendApiClient;
    zoneTabs: ZoneTabsManager;
    cacheTabs: GeocacheTabsManager;
    mapFactory: MapWidgetFactory;
    preferences: PreferenceService;
    commands: CommandService;
    shell: ApplicationShell;
    /** Ferme le dialog AVANT d'exécuter l'action (évite le vol de focus). */
    onAction: (action: () => unknown) => void;
    onDismiss: () => void;
}

interface QuickResults {
    geocaches: { id: number; gc_code: string; name: string; zone_name: string }[];
    zones: { id: number; name: string }[];
    plugins: string[];
    alphabets: { id: number | string; name: string }[];
}

type AddressState =
    | { status: 'loading'; for: string }
    | { status: 'error'; for: string }
    | { status: 'ready'; for: string; results: MapSearchTarget[] };

interface PaletteOption {
    /** Clé interne stable (sélection), indépendante du DOM. */
    key: string;
    group: string;
    icon: string;
    title: string;
    subtitle?: string;
    run: () => unknown;
    /** Exécute sans fermer le dialog (ex. ligne « Chercher en ligne »). */
    keepOpen?: boolean;
}

const fold = (text: string): string =>
    text.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');

const ADDRESS_ONLY_PREFIX = '@';
const COMMAND_PREFIX = '>';
const MAX_QUERY_LENGTH = 120;

export const UniversalSearch: React.FC<UniversalSearchProps> = props => {
    const { api, zoneTabs, cacheTabs, mapFactory, preferences, commands, shell, onAction, onDismiss } = props;

    const [query, setQuery] = React.useState('');
    const [selectedId, setSelectedId] = React.useState<string | undefined>(undefined);
    const [quick, setQuick] = React.useState<{ for: string; data: QuickResults | 'loading' | 'error' } | undefined>(undefined);
    const [addresses, setAddresses] = React.useState<AddressState | undefined>(undefined);
    const listRef = React.useRef<HTMLUListElement>(null);
    const inputRef = React.useRef<HTMLInputElement>(null);
    const quickRequestRef = React.useRef(0);
    const geocodeRequestRef = React.useRef(0);

    const normalized = normalizeQuery(query);
    const commandMode = query.startsWith(COMMAND_PREFIX);
    const commandNeedle = fold(query.slice(1).trim());
    const addressOnly = query.startsWith(ADDRESS_ONLY_PREFIX);
    const addressText = addressOnly ? query.slice(1).trim() : normalized;
    const position = !commandMode ? parsePosition(query) : undefined;
    const tooLong = !commandMode && normalized.length > MAX_QUERY_LENGTH;
    const quickEligible = !commandMode && !addressOnly && !position && !tooLong && normalized.length >= 2;

    /** Invalide toute requête en vol et réinitialise la saisie courante. */
    const changeQuery = React.useCallback((value: string): void => {
        ++geocodeRequestRef.current;
        setAddresses(undefined);
        setSelectedId(undefined);
        setQuery(value);
    }, []);

    // Aucune promesse tardive ne doit s'afficher après démontage.
    React.useEffect(() => () => {
        ++quickRequestRef.current;
        ++geocodeRequestRef.current;
    }, []);

    // --- Géocodage explicite (jamais automatique) ----------------------------
    const runGeocode = React.useCallback(async (text: string): Promise<void> => {
        const requestId = ++geocodeRequestRef.current;
        setAddresses({ status: 'loading', for: text });
        try {
            const outcome = await geocodeAddress(text, {
                provider: preferences.get('geoApp.map.geocoding.provider', 'photon'),
                geoapifyApiKey: preferences.get('geoApp.map.geocoding.geoapifyApiKey', ''),
                autoFallback: preferences.get('geoApp.map.geocoding.autoFallback', true),
                lang: navigator.language,
                limit: 5
            });
            if (requestId !== geocodeRequestRef.current) {
                return;
            }
            if (outcome.results.length === 0) {
                setAddresses({ status: 'error', for: text });
            } else {
                setAddresses({ status: 'ready', for: text, results: outcome.results });
                // Premier résultat d'adresse actif et visible.
                setSelectedId('addr:0');
            }
        } catch {
            if (requestId === geocodeRequestRef.current) {
                setAddresses({ status: 'error', for: text });
            }
        }
    }, [preferences]);

    // --- Recherche locale distante : debounce + abort + anti-stale ----------
    React.useEffect(() => {
        if (!quickEligible) {
            setQuick(undefined);
            return;
        }
        const requestId = ++quickRequestRef.current;
        setQuick({ for: normalized, data: 'loading' });
        const controller = new AbortController();
        const timer = setTimeout(() => {
            api.requestJson<QuickResults>(`/api/search/quick?q=${encodeURIComponent(normalized)}`, { signal: controller.signal })
                .then(results => {
                    if (requestId === quickRequestRef.current && !controller.signal.aborted) {
                        setQuick({ for: normalized, data: results });
                    }
                })
                .catch(() => {
                    if (requestId === quickRequestRef.current && !controller.signal.aborted) {
                        setQuick({ for: normalized, data: 'error' });
                    }
                });
        }, 180);
        return () => {
            clearTimeout(timer);
            controller.abort();
        };
    }, [quickEligible, normalized, api]);

    // Ne jamais afficher les résultats d'une requête précédente.
    const quickNow = quick && quick.for === normalized ? quick.data : undefined;
    const addressesNow = addresses && addresses.for === addressText ? addresses : undefined;

    const showPositionOnMap = React.useCallback(async (target: MapSearchTarget): Promise<void> => {
        const widget = await mapFactory.openGeneralMap();
        widget.showSearchTarget(target);
    }, [mapFactory]);

    // --- Construction des options ------------------------------------------
    const options = React.useMemo<PaletteOption[]>(() => {
        const list: PaletteOption[] = [];
        const pushCommand = (id: string, label: string, icon: string, subtitle?: string): void => {
            list.push({
                key: `cmd:${id}`,
                group: 'Actions',
                icon,
                title: label,
                subtitle,
                run: () => commands.executeCommand(id)
            });
        };
        // Résultats d'adresse (mode @ ou texte ordinaire) : en mode chargement
        // ou erreur on n'affiche rien ici — le statut est dérivé plus bas.
        const addressOptions = (text: string): PaletteOption[] => {
            if (addressesNow?.status === 'ready') {
                return addressesNow.results.map((result, i) => ({
                    key: `addr:${i}`,
                    group: 'Adresses',
                    icon: 'codicon-location',
                    title: result.label,
                    subtitle: 'Adresse',
                    run: () => showPositionOnMap(result)
                }));
            }
            if (addressesNow) {
                return [];
            }
            return text.length >= 2 ? [{
                key: 'geocode:run',
                group: 'En ligne',
                icon: 'codicon-globe',
                title: `Chercher « ${text} » en ligne`,
                subtitle: 'Géocodage d’adresse',
                run: () => runGeocode(text),
                keepOpen: true
            }] : [];
        };

        if (commandMode) {
            for (const entry of UNIVERSAL_SEARCH_COMMANDS) {
                if (!commandNeedle || fold(entry.label).includes(commandNeedle)) {
                    pushCommand(entry.id, entry.label, entry.icon, 'Commande');
                }
            }
            return list;
        }

        if (position) {
            const label = `${position.latitude.toFixed(6)}, ${position.longitude.toFixed(6)}`;
            list.push({
                key: 'pos:direct',
                group: 'Coordonnées',
                icon: 'codicon-location',
                title: `Centrer la carte sur ${label}`,
                run: () => showPositionOnMap({ latitude: position.latitude, longitude: position.longitude, label })
            });
            return list;
        }

        if (addressOnly) {
            return addressOptions(addressText);
        }

        if (normalized.length === 0) {
            // Vue initiale : récents + actions choisies.
            for (const item of readHistory(api.getBaseUrl()).slice(0, 5)) {
                list.push(item.kind === 'zone'
                    ? {
                        key: `zone:${item.id}`,
                        group: 'Récents',
                        icon: 'codicon-layers',
                        title: item.name,
                        subtitle: 'Zone',
                        run: () => zoneTabs.openZone({ zoneId: item.id, zoneName: item.name })
                    }
                    : {
                        key: `cache:${item.id}`,
                        group: 'Récents',
                        icon: 'codicon-location',
                        title: item.name,
                        subtitle: item.gcCode ?? 'Géocache',
                        run: () => cacheTabs.openGeocacheDetails({ geocacheId: item.id, name: item.name })
                    });
            }
            for (const entry of UNIVERSAL_SEARCH_COMMANDS.slice(0, 5)) {
                pushCommand(entry.id, entry.label, entry.icon);
            }
            return list;
        }

        if (quickNow && quickNow !== 'loading' && quickNow !== 'error') {
            // Code GC exact en premier (ordre du backend), avant les onglets.
            for (const cache of quickNow.geocaches) {
                list.push({
                    key: `cache:${cache.id}`,
                    group: 'Géocaches',
                    icon: 'codicon-location',
                    title: `${cache.gc_code} — ${cache.name}`,
                    subtitle: cache.zone_name,
                    run: () => cacheTabs.openGeocacheDetails({ geocacheId: cache.id, name: cache.name })
                });
            }
            for (const zone of quickNow.zones) {
                list.push({
                    key: `zone:${zone.id}`,
                    group: 'Zones',
                    icon: 'codicon-layers',
                    title: zone.name,
                    subtitle: 'Zone',
                    run: () => zoneTabs.openZone({ zoneId: zone.id, zoneName: zone.name })
                });
            }
            for (const name of quickNow.plugins) {
                list.push({
                    key: `plugin:${name}`,
                    group: 'Outils',
                    icon: 'codicon-extensions',
                    title: name,
                    subtitle: 'Plugin',
                    run: () => window.dispatchEvent(new CustomEvent('geoapp-open-plugin', { detail: { pluginName: name } }))
                });
            }
            for (const alphabet of quickNow.alphabets) {
                list.push({
                    key: `alphabet:${alphabet.id}`,
                    group: 'Outils',
                    icon: 'codicon-symbol-text',
                    title: alphabet.name,
                    subtitle: 'Alphabet',
                    run: () => window.dispatchEvent(new CustomEvent('geoapp-open-alphabet', { detail: { alphabetId: alphabet.id } }))
                });
            }
        }

        // Onglets principaux dont le titre correspond.
        const needle = fold(normalized);
        for (const widget of shell.getWidgets('main')) {
            const title = widget.title.label;
            if (title && fold(title).includes(needle)) {
                const widgetId = widget.id;
                list.push({
                    key: `tab:${widgetId}`,
                    group: 'Onglets',
                    icon: 'codicon-browser',
                    title,
                    subtitle: 'Onglet ouvert',
                    run: () => shell.activateWidget(widgetId)
                });
            }
        }

        // Actions correspondantes (insensible casse/diacritiques).
        for (const entry of UNIVERSAL_SEARCH_COMMANDS) {
            if (fold(entry.label).includes(needle)) {
                pushCommand(entry.id, entry.label, entry.icon);
            }
        }

        // Adresses déjà récupérées + géocodage explicite en dernier, texte
        // plausible seulement (pas code GC / URL / paire numérique invalide).
        if (isPlausibleAddress(normalized)) {
            list.push(...addressOptions(normalized));
        }

        return list;
    }, [query, normalized, commandMode, commandNeedle, addressOnly, addressText, position,
        quickNow, addressesNow, api, zoneTabs, cacheTabs, commands, shell, runGeocode, showPositionOnMap]);

    function isPlausibleAddress(text: string): boolean {
        if (text.length < 3) {
            return false;
        }
        if (/^GC[A-Z0-9]+$/i.test(text) || /^https?:\/\//i.test(text) || /^www\./i.test(text)) {
            return false;
        }
        // Paire « presque numérique » : probablement des coordonnées ratées.
        if (/^[\d\s.,;°'"NSEWO-]+$/i.test(text) && /\d/.test(text)) {
            return false;
        }
        return true;
    }

    // --- Sélection -----------------------------------------------------------
    const activeIndex = React.useMemo(() => {
        const byId = selectedId ? options.findIndex(o => o.key === selectedId) : -1;
        if (byId >= 0) {
            return byId;
        }
        // Défaut : première option « finale » (jamais la ligne géocode seule
        // pour une requête ordinaire ; en mode @ la ligne est sélectionnable).
        return options.findIndex(o => !o.keepOpen || addressOnly);
    }, [options, selectedId, addressOnly]);

    React.useEffect(() => {
        listRef.current?.querySelector('[data-active="true"]')?.scrollIntoView({ block: 'nearest' });
    }, [selectedId, activeIndex]);

    // --- Statut dérivé -------------------------------------------------------
    let status = '';
    if (addressesNow?.status === 'loading') {
        status = `Recherche en ligne de « ${addressesNow.for} »…`;
    } else if (addressesNow?.status === 'ready') {
        const count = addressesNow.results.length;
        status = count === 1 ? '1 adresse trouvée.' : `${count} adresses trouvées.`;
    } else if (addressesNow?.status === 'error') {
        status = '';
    } else if (addressOnly) {
        status = addressText.length < 2 ? 'Saisissez une adresse après @.' : 'Entrée pour chercher cette adresse en ligne.';
    } else if (commandMode) {
        status = options.length ? '' : 'Aucune commande correspondante.';
    } else if (position) {
        status = '';
    } else if (normalized.length === 0) {
        status = '';
    } else if (tooLong) {
        status = `Requête trop longue (${MAX_QUERY_LENGTH} caractères maximum).`;
    } else if (normalized.length < 2) {
        status = 'Saisissez au moins 2 caractères.';
    } else if (quickNow === 'loading' || (quickEligible && !quickNow)) {
        status = 'Recherche…';
    } else if (quickNow === 'error') {
        status = 'Serveur indisponible. Les actions locales restent utilisables.';
    } else if (quickNow) {
        const local = quickNow.geocaches.length + quickNow.zones.length + quickNow.plugins.length + quickNow.alphabets.length;
        status = local === 0 && options.length === 0 ? 'Aucun résultat local.' : '';
    }
    // Un seul résultat « en ligne » non sélectionné : guider sans envoyer.
    if (!status && options.length > 0 && activeIndex < 0) {
        status = '↓ pour choisir la recherche en ligne.';
    }

    const activate = React.useCallback((option: PaletteOption | undefined): void => {
        if (!option) {
            return;
        }
        if (option.keepOpen) {
            Promise.resolve(option.run()).catch(() => { /* statut dérivé de l'état */ });
            return;
        }
        onAction(() => option.run());
    }, [onAction]);

    const selectOffset = React.useCallback((offset: number): void => {
        if (!options.length) {
            return;
        }
        const current = activeIndex;
        const next = current < 0
            ? (offset > 0 ? 0 : options.length - 1)
            : (current + offset + options.length) % options.length;
        setSelectedId(options[next].key);
    }, [options, activeIndex]);

    const handleKeyDown = (event: React.KeyboardEvent): void => {
        if (event.nativeEvent.isComposing) {
            return;
        }
        if (event.key === 'ArrowDown') {
            event.preventDefault();
            selectOffset(1);
        } else if (event.key === 'ArrowUp') {
            event.preventDefault();
            selectOffset(-1);
        } else if (event.key === 'Enter') {
            event.preventDefault();
            if (activeIndex >= 0) {
                activate(options[activeIndex]);
            }
        } else if (event.key === 'Escape') {
            // Le gestionnaire global de Theia peut consommer Escape avant
            // l'événement 'cancel' natif du dialog : fermer explicitement.
            event.preventDefault();
            event.stopPropagation();
            onDismiss();
        }
    };

    const listboxId = React.useId();
    const activeDomId = activeIndex >= 0 ? `${listboxId}-opt-${activeIndex}` : undefined;
    let lastGroup: string | undefined;

    return (
        <div className='geoapp-us' role='presentation'>
            <div className='geoapp-us-input'>
                <span aria-hidden='true' className='codicon codicon-search geoapp-us-leading' />
                <SearchInput
                    ref={inputRef}
                    label='Rechercher dans GeoApp'
                    placeholder='Code GC, zone, outil, coordonnées ou adresse…'
                    value={query}
                    autoFocus
                    role='combobox'
                    aria-expanded={true}
                    aria-controls={listboxId}
                    aria-activedescendant={activeDomId}
                    onChange={event => changeQuery(event.target.value)}
                    onKeyDown={handleKeyDown}
                />
                {query.length > 0 && (
                    <IconButton icon='codicon-clear-all' label='Effacer' onClick={() => { changeQuery(''); inputRef.current?.focus(); }} />
                )}
                <IconButton icon='codicon-close' label='Fermer' onClick={onDismiss} />
            </div>
            <ul ref={listRef} id={listboxId} className='geoapp-us-list' role='listbox' aria-label='Résultats'>
                {options.map((option, index) => {
                    const groupLabel = option.group !== lastGroup ? option.group : undefined;
                    lastGroup = option.group;
                    return (
                        <React.Fragment key={option.key}>
                            {groupLabel && <li className='geoapp-us-group' role='presentation'>{groupLabel}</li>}
                            <li
                                id={`${listboxId}-opt-${index}`}
                                role='option'
                                aria-selected={index === activeIndex}
                                data-active={index === activeIndex}
                                className='geoapp-us-row'
                                onMouseMove={() => setSelectedId(option.key)}
                                onClick={() => activate(option)}
                            >
                                <span aria-hidden='true' className={`codicon ${option.icon} geoapp-us-icon`} />
                                <span className='geoapp-us-title' title={option.title}>{option.title}</span>
                                {option.subtitle && <span className='geoapp-us-sub'>{option.subtitle}</span>}
                            </li>
                        </React.Fragment>
                    );
                })}
            </ul>
            {addressesNow?.status === 'error' && (
                <div className='geoapp-us-inline' role='status'>
                    La recherche en ligne a échoué ou n’a rien trouvé.
                    <button type='button' className='geoapp-us-retry' onClick={() => void runGeocode(addressText)}>Réessayer</button>
                </div>
            )}
            <div className='geoapp-us-status' role='status' aria-live='polite'>{status}</div>
            <div className='geoapp-us-footer'>
                <kbd>↑↓</kbd> Naviguer · <kbd>Entrée</kbd> Ouvrir · <kbd>Échap</kbd> Fermer
                {query.length === 0 && <span className='geoapp-us-footer-hint'> · <kbd>&gt;</kbd> Commandes · <kbd>@</kbd> Adresse</span>}
            </div>
        </div>
    );
};
