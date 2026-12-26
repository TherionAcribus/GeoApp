import * as React from 'react';
import type { Geocache } from './geocaches-table';
import type { FriendZoneScanEntry } from './friends-types';
import { coverageLabel, coveredSet, friendFindCell, scanCoverage } from './friend-scan-state';
import type { FriendScanCoverage } from './friend-scan-state';

/**
 * Panneau de résultat de l'analyse des amis sur une zone.
 *
 * Répond directement à la question : « quels amis n'ont pas fait quelles caches ? »
 *
 * Deux modes :
 * - **Résumé** : une ligne par ami, avec barre de progression (trouvées / total)
 *   et bouton « Voir manquantes » qui active le filtre de la table.
 * - **Matrice** : ami × cache, avec ✓ / ✗ / —. Collapsible si la zone est grande.
 *
 * Le panneau utilise les données déjà chargées par le widget (`friendFinds`,
 * `friendScans`, `rows`) : aucun appel API supplémentaire.
 */

export interface ZoneFriendAnalysisPanelProps {
    /** Caches de la zone (pour le total et la matrice). */
    rows: Geocache[];
    /** « Qui a trouvé quoi » : code GC -> pseudos d'amis. */
    friendFinds: Record<string, string[]>;
    /** État des scans par ami (vérifié le…, obsolète…). */
    friendScans: FriendZoneScanEntry[];
    /** Ami sélectionné pour le filtre « manquantes pour X » (null = aucun). */
    missingForFriend: string | null;
    /** Active le filtre « manquantes pour X » dans la table. */
    onMissingForFriendChange: (friend: string | null) => void;
    /** Ouvre une géocache (clic sur une cellule de la matrice). */
    onOpenGeocache?: (geocache: Geocache) => void;
    /**
     * Amis à afficher. Par défaut, tous ceux que connaissent `friendFinds` et
     * `friendScans` ; le panneau de sortie passe les amis cochés, pour que le
     * résultat réponde sur la sortie qu'on prépare et pas sur toute la zone.
     */
    friendNames?: string[];
    /**
     * Rendu resserré pour la colonne latérale (~280 px) : le titre et le
     * décompte disparaissent — la section qui l'accueille les porte déjà — et
     * il ne reste que le choix de vue.
     */
    compact?: boolean;
}

type ViewMode = 'summary' | 'matrix';

export const ZoneFriendAnalysisPanel: React.FC<ZoneFriendAnalysisPanelProps> = props => {
    const [mode, setMode] = React.useState<ViewMode>('summary');
    const [collapsed, setCollapsed] = React.useState(false);

    // Liste triée des amis (union de friendFinds et friendScans), sauf si
    // l'appelant impose la sienne.
    const givenNames = props.friendNames;
    const friendNames = React.useMemo(() => {
        if (givenNames) {
            return [...givenNames].sort((a, b) => a.localeCompare(b, 'fr', { sensitivity: 'base' }));
        }
        const names = new Set<string>();
        for (const list of Object.values(props.friendFinds)) {
            for (const name of list) {
                names.add(name);
            }
        }
        for (const scan of props.friendScans) {
            names.add(scan.friend);
        }
        return Array.from(names).sort((a, b) => a.localeCompare(b, 'fr', { sensitivity: 'base' }));
    }, [givenNames, props.friendFinds, props.friendScans]);

    if (friendNames.length === 0 || props.rows.length === 0) {
        return null;
    }

    const totalCaches = props.rows.length;

    // Pour chaque ami : caches trouvées, caches sans trouvaille connue, et
    // couverture de l'analyse — c'est elle qui dit si une absence est une
    // information (« pas trouvée ») ou un manque de données (« inconnue »).
    const scanByFriend = new Map(props.friendScans.map(s => [s.friend, s]));
    // Le périmètre de la couverture est le périmètre affiché : les caches du
    // panneau (la zone entière, ou celles de la sortie). La couverture étant
    // par cache, un scan de périmètre y est pleinement exploitable.
    const scopeCodes = props.rows.map(r => r.gc_code);
    const friendStats = friendNames.map(name => {
        const foundCodes = new Set<string>();
        for (const [gcCode, finders] of Object.entries(props.friendFinds)) {
            if (finders.includes(name)) {
                foundCodes.add(gcCode);
            }
        }
        const foundInZone = props.rows.filter(r => foundCodes.has(r.gc_code)).length;
        const scan = scanByFriend.get(name);
        const covered = coveredSet(scan);
        return {
            name,
            found: foundInZone,
            // « Manquantes » n'a de sens que sur couverture fiable ; sinon ce
            // compteur désigne les caches restant à vérifier.
            missing: totalCaches - foundInZone,
            total: totalCaches,
            coverage: scanCoverage(scan, scopeCodes),
            scannedAt: scan?.scanned_at ?? null,
            // Caches du périmètre vérifiées sans trouvaille : vrais négatifs.
            verifiedMissing: props.rows.filter(
                r => !foundCodes.has(r.gc_code) && covered.has(r.gc_code)
            ).length,
            // Ni trouvées ni vérifiées : les vraies « à vérifier ».
            unknown: props.rows.filter(
                r => !foundCodes.has(r.gc_code) && !covered.has(r.gc_code)
            ).length,
        };
    });

    // Tri : les analyses fiables d'abord (leurs manquantes sont exploitables),
    // puis celles à revérifier, puis les jamais analysés.
    const coverageRank: Record<FriendScanCoverage, number> = {
        fresh: 0, partial: 1, stale: 1, unscanned: 2,
    };
    friendStats.sort((a, b) =>
        (coverageRank[a.coverage] - coverageRank[b.coverage]) || (b.missing - a.missing));

    if (collapsed) {
        return (
            <div style={{
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                padding: '6px 10px',
                marginBottom: 8,
                borderRadius: 4,
                border: '1px solid var(--theia-panel-border)',
                background: 'var(--theia-editor-background)',
                fontSize: '0.85em',
            }}>
                <span className='codicon codicon-organization' />
                {!props.compact && <strong>Résultat amis</strong>}
                <span style={{ color: 'var(--theia-descriptionForeground)' }}>
                    {friendNames.length} ami(s) · {totalCaches} cache(s)
                </span>
                <button
                    className='theia-button secondary'
                    onClick={() => setCollapsed(false)}
                    title='Déplier'
                    style={{ marginLeft: 'auto', padding: '2px 8px' }}
                >
                    <span className='codicon codicon-chevron-down' />
                </button>
            </div>
        );
    }

    return (
        <div style={{
            marginBottom: 8,
            borderRadius: 4,
            border: '1px solid var(--theia-panel-border)',
            background: 'var(--theia-editor-background)',
            overflow: 'hidden',
        }}>
            {/* En-tête du panneau */}
            <div style={{
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                padding: '6px 10px',
                borderBottom: '1px solid var(--theia-panel-border)',
            }}>
                {!props.compact && (
                    <>
                        <span className='codicon codicon-organization' />
                        <strong>Résultat de l'analyse amis</strong>
                        <span style={{ color: 'var(--theia-descriptionForeground)', fontSize: '0.85em' }}>
                            {friendNames.length} ami(s) · {totalCaches} cache(s)
                        </span>
                    </>
                )}
                <div style={{ flex: 1 }} />
                {/* Sélecteur de mode */}
                <button
                    className={`theia-button ${mode === 'summary' ? '' : 'secondary'}`}
                    onClick={() => setMode('summary')}
                    title='Vue par ami'
                    style={{ padding: '2px 8px', fontSize: '0.85em' }}
                >
                    Par ami
                </button>
                <button
                    className={`theia-button ${mode === 'matrix' ? '' : 'secondary'}`}
                    onClick={() => setMode('matrix')}
                    title='Matrice ami × cache'
                    style={{ padding: '2px 8px', fontSize: '0.85em' }}
                >
                    Matrice
                </button>
                <button
                    className='theia-button secondary'
                    onClick={() => setCollapsed(true)}
                    title='Replier'
                    style={{ padding: '2px 8px' }}
                >
                    <span className='codicon codicon-chevron-up' />
                </button>
            </div>

            {/* Contenu */}
            <div style={{ maxHeight: 320, overflow: 'auto', padding: '4px 10px' }}>
                {mode === 'summary' ? (
                    <SummaryView
                        stats={friendStats}
                        missingForFriend={props.missingForFriend}
                        onMissingForFriendChange={props.onMissingForFriendChange}
                        compact={props.compact}
                    />
                ) : (
                    <MatrixView
                        rows={props.rows}
                        friendNames={friendNames}
                        friendFinds={props.friendFinds}
                        scanByFriend={scanByFriend}
                        onOpenGeocache={props.onOpenGeocache}
                    />
                )}
            </div>
        </div>
    );
};

// -------------------------------------------------- Vue résumé par ami

interface FriendStatRow {
    name: string;
    found: number;
    /** Caches sans trouvaille connue : « manquantes » si fiable, « à vérifier » sinon. */
    missing: number;
    /** Dont vrais négatifs (caches vérifiées, pas de trouvaille). */
    verifiedMissing: number;
    /** Dont inconnues (ni trouvées ni vérifiées). */
    unknown: number;
    total: number;
    coverage: FriendScanCoverage;
    scannedAt: string | null;
}

const SummaryView: React.FC<{
    stats: FriendStatRow[];
    missingForFriend: string | null;
    onMissingForFriendChange: (friend: string | null) => void;
    /** Colonne latérale : la ligne passe sur deux niveaux au lieu de déborder. */
    compact?: boolean;
}> = ({ stats, missingForFriend, onMissingForFriendChange, compact }) => {
    return (
        <div>
            {stats.map(stat => {
                const isActive = missingForFriend === stat.name;
                const pct = stat.total > 0 ? Math.round(100 * stat.found / stat.total) : 0;
                return (
                    <div
                        key={stat.name}
                        style={{
                            display: 'flex',
                            alignItems: 'center',
                            flexWrap: compact ? 'wrap' : 'nowrap',
                            gap: compact ? 4 : 8,
                            padding: '4px 0',
                            borderBottom: '1px solid var(--theia-panel-border)',
                        }}
                    >
                        {/* Pseudo */}
                        <span style={{
                            minWidth: compact ? 0 : 120,
                            flex: compact ? 1 : undefined,
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                            fontWeight: isActive ? 'bold' : 'normal',
                        }}>
                            {stat.name}
                        </span>

                        {/* Statut de l'analyse : c'est lui qui décide si les
                            caches restantes sont des « manquantes » ou de
                            simples inconnues à vérifier. */}
                        <span
                            style={{
                                fontSize: '0.75em',
                                color: stat.coverage === 'fresh'
                                    ? 'var(--theia-charts-green)'
                                    : stat.coverage === 'unscanned'
                                        ? 'var(--theia-descriptionForeground)'
                                        : 'var(--theia-charts-orange)',
                            }}
                            title={stat.coverage === 'unscanned'
                                ? 'Jamais analysé : ses absences ne sont pas des informations.'
                                : stat.coverage === 'partial'
                                    ? 'Périmètre partiellement vérifié : les absences ne sont garanties que sur les caches vérifiées (voir la matrice).'
                                    : stat.coverage === 'stale'
                                        ? 'Rien de vérifié de frais sur ce périmètre : analyse trop ancienne, tronquée, ou jamais faite ici.'
                                        : stat.scannedAt
                                            ? `Périmètre entièrement vérifié — dernier scan le ${new Date(stat.scannedAt).toLocaleDateString('fr-FR')}`
                                            : 'Périmètre entièrement vérifié'}
                        >
                            {coverageLabel(stat.coverage)}
                        </span>

                        {/* Barre de progression (seconde ligne en mode resserré) */}
                        <div style={{
                            flex: 1,
                            flexBasis: compact ? '100%' : undefined,
                            order: compact ? 1 : undefined,
                            height: 8,
                            borderRadius: 4,
                            backgroundColor: 'var(--theia-panel-border)',
                            overflow: 'hidden',
                            position: 'relative',
                        }}>
                            <div style={{
                                width: `${pct}%`,
                                height: '100%',
                                backgroundColor: 'var(--theia-charts-green)',
                                transition: 'width 0.3s',
                            }} />
                        </div>

                        {/* Compteurs */}
                        <span style={{
                            minWidth: compact ? 0 : 80,
                            textAlign: 'right',
                            fontSize: '0.85em',
                            whiteSpace: 'nowrap',
                            color: 'var(--theia-descriptionForeground)',
                        }}>
                            <strong style={{ color: 'var(--theia-charts-green)' }}>{stat.found}</strong>
                            {` / ${stat.total}`}
                            {stat.missing > 0 && stat.coverage !== 'unscanned' && (
                                <span style={{ whiteSpace: 'nowrap' }}>
                                    {stat.verifiedMissing > 0 && (
                                        <span style={{ color: 'var(--theia-charts-red)' }}>
                                            {compact
                                                ? ` (−${stat.verifiedMissing})`
                                                : ` (${stat.verifiedMissing} manquante${stat.verifiedMissing > 1 ? 's' : ''})`}
                                        </span>
                                    )}
                                    {stat.unknown > 0 && (
                                        <span style={{ color: 'var(--theia-charts-orange)' }}>
                                            {compact
                                                ? ` (?${stat.unknown})`
                                                : ` (${stat.unknown} à vérifier)`}
                                        </span>
                                    )}
                                </span>
                            )}
                        </span>

                        {/* Filtre « manquantes » : seulement si l'absence de
                            trouvaille veut dire quelque chose. Sur un ami jamais
                            analysé, il afficherait toute la zone — inutile et
                            trompeur. */}
                        {stat.missing > 0 && stat.coverage !== 'unscanned' && (
                            <button
                                className={`theia-button ${isActive ? '' : 'secondary'}`}
                                onClick={() => onMissingForFriendChange(isActive ? null : stat.name)}
                                title={isActive
                                    ? 'Désactiver le filtre'
                                    : stat.coverage === 'fresh'
                                        ? `Filtrer la table sur les ${stat.missing} cache(s) manquante(s) pour ${stat.name}`
                                        : `Filtrer la table sur les ${stat.missing} cache(s) sans trouvaille connue pour ${stat.name} (analyse à revérifier)`}
                                style={{ padding: '2px 8px', fontSize: '0.8em', whiteSpace: 'nowrap' }}
                            >
                                {isActive
                                    ? '✕'
                                    : stat.coverage === 'fresh'
                                        ? (compact ? 'Manquantes' : 'Voir manquantes')
                                        : 'À vérifier'}
                            </button>
                        )}
                    </div>
                );
            })}
        </div>
    );
};

// -------------------------------------------------- Vue matrice

const MatrixView: React.FC<{
    rows: Geocache[];
    friendNames: string[];
    friendFinds: Record<string, string[]>;
    /** État des scans par ami : sans lui, « absent » serait rendu « non trouvée ». */
    scanByFriend: Map<string, FriendZoneScanEntry>;
    onOpenGeocache?: (geocache: Geocache) => void;
}> = ({ rows, friendNames, friendFinds, scanByFriend, onOpenGeocache }) => {
    // Pré-calcul : pour chaque ami, un Set des gc_code trouvés, et un Set des
    // gc_code fraîchement vérifiés — c'est le second qui donne un sens aux
    // absences, cache par cache.
    const friendFoundSets = React.useMemo(() => {
        const map = new Map<string, Set<string>>();
        for (const name of friendNames) {
            const set = new Set<string>();
            for (const [gcCode, finders] of Object.entries(friendFinds)) {
                if (finders.includes(name)) {
                    set.add(gcCode);
                }
            }
            map.set(name, set);
        }
        return map;
    }, [friendNames, friendFinds]);

    const friendCoveredSets = React.useMemo(() => {
        const map = new Map<string, Set<string>>();
        for (const name of friendNames) {
            map.set(name, coveredSet(scanByFriend.get(name)));
        }
        return map;
    }, [friendNames, scanByFriend]);

    // Paginer les colonnes plutôt que tronquer la matrice : au-delà de 20
    // caches, on navigue par pages au lieu de perdre le reste de la zone.
    const MAX_COLUMNS = 20;
    const pageCount = Math.ceil(rows.length / MAX_COLUMNS);
    const [page, setPage] = React.useState(0);
    const safePage = Math.min(page, pageCount - 1);
    const visibleRows = rows.slice(safePage * MAX_COLUMNS, (safePage + 1) * MAX_COLUMNS);

    return (
        <div style={{ overflow: 'auto' }}>
            {/* Légende : « pas de trouvaille » n'est « non trouvée » que si
                l'analyse de l'ami couvre la zone de façon complète et récente. */}
            <div style={{
                fontSize: '0.78em',
                color: 'var(--theia-descriptionForeground)',
                padding: '2px 0 6px',
                whiteSpace: 'nowrap',
            }}>
                ✓ trouvée · ✗ pas trouvée (analyse à jour) · ? non vérifiée
            </div>
            {pageCount > 1 && (
                <div style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 6,
                    paddingBottom: 6,
                    fontSize: '0.78em',
                    color: 'var(--theia-descriptionForeground)',
                }}>
                    <button
                        className='theia-button secondary'
                        style={{ padding: '0 6px' }}
                        disabled={safePage === 0}
                        onClick={() => setPage(safePage - 1)}
                        title='Page précédente'
                    >
                        ‹
                    </button>
                    <span>
                        {`Caches ${safePage * MAX_COLUMNS + 1}–${Math.min(rows.length, (safePage + 1) * MAX_COLUMNS)} sur ${rows.length}`}
                    </span>
                    <button
                        className='theia-button secondary'
                        style={{ padding: '0 6px' }}
                        disabled={safePage >= pageCount - 1}
                        onClick={() => setPage(safePage + 1)}
                        title='Page suivante'
                    >
                        ›
                    </button>
                </div>
            )}
            <table style={{
                borderCollapse: 'collapse',
                fontSize: '0.8em',
                width: '100%',
            }}>
                <thead>
                    <tr>
                        <th style={{
                            position: 'sticky',
                            left: 0,
                            background: 'var(--theia-editor-background)',
                            borderBottom: '1px solid var(--theia-panel-border)',
                            padding: '4px 8px',
                            textAlign: 'left',
                            minWidth: 100,
                        }}>
                            Ami
                        </th>
                        {visibleRows.map(gc => (
                            <th
                                key={gc.gc_code}
                                style={{
                                    borderBottom: '1px solid var(--theia-panel-border)',
                                    padding: '4px 4px',
                                    textAlign: 'center',
                                    maxWidth: 60,
                                    overflow: 'hidden',
                                    textOverflow: 'ellipsis',
                                    whiteSpace: 'nowrap',
                                }}
                                title={`${gc.name} (${gc.gc_code})`}
                            >
                                <span
                                    style={{ cursor: onOpenGeocache ? 'pointer' : 'default' }}
                                    onClick={onOpenGeocache ? () => onOpenGeocache(gc) : undefined}
                                >
                                    {gc.gc_code.replace('GC', '')}
                                </span>
                            </th>
                        ))}
                    </tr>
                </thead>
                <tbody>
                    {friendNames.map(name => {
                        const foundSet = friendFoundSets.get(name) ?? new Set();
                        const covered = friendCoveredSets.get(name) ?? new Set<string>();
                        return (
                            <tr key={name}>
                                <td style={{
                                    position: 'sticky',
                                    left: 0,
                                    background: 'var(--theia-editor-background)',
                                    borderBottom: '1px solid var(--theia-panel-border)',
                                    padding: '4px 8px',
                                    fontWeight: 'bold',
                                    whiteSpace: 'nowrap',
                                }}>
                                    {name}
                                </td>
                                {visibleRows.map(gc => {
                                    const cell = friendFindCell(foundSet.has(gc.gc_code), covered.has(gc.gc_code));
                                    return (
                                        <td
                                            key={gc.gc_code}
                                            style={{
                                                borderBottom: '1px solid var(--theia-panel-border)',
                                                padding: '4px',
                                                textAlign: 'center',
                                            }}
                                        >
                                            {cell === 'found' ? (
                                                <span
                                                    style={{ color: 'var(--theia-charts-green)', fontWeight: 'bold' }}
                                                    title={`${name} a trouvé ${gc.gc_code}`}
                                                >
                                                    ✓
                                                </span>
                                            ) : cell === 'not_found' ? (
                                                <span
                                                    style={{ color: 'var(--theia-charts-red)', opacity: 0.5 }}
                                                    title={`${name} n'a pas trouvé ${gc.gc_code} (analyse à jour)`}
                                                >
                                                    ✗
                                                </span>
                                            ) : (
                                                <span
                                                    style={{
                                                        color: scanByFriend.get(name)?.scanned
                                                            ? 'var(--theia-charts-orange)'
                                                            : 'var(--theia-descriptionForeground)',
                                                        opacity: 0.7,
                                                    }}
                                                    title={scanByFriend.get(name)?.scanned
                                                        ? `${gc.gc_code} pas fraîchement vérifiée pour ${name} : à vérifier`
                                                        : `${name} n'a jamais été analysé : inconnu`}
                                                >
                                                    ?
                                                </span>
                                            )}
                                        </td>
                                    );
                                })}
                            </tr>
                        );
                    })}
                </tbody>
            </table>
        </div>
    );
};
