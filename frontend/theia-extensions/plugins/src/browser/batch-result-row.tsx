/**
 * Ligne de résultat individuel de l'exécution groupée de plugins.
 *
 * Composant d'affichage extrait du widget batch : il ne contient aucune
 * logique d'exécution, seulement le rendu d'un résultat et les boutons
 * d'action qui remontent au widget via les callbacks.
 */

import * as React from '@theia/core/shared/react';
import { BatchGeocacheResult } from './batch-types';
import { StatusIcon } from './status-icon';

export interface BatchResultRowProps {
    result: BatchGeocacheResult;
    originalCoordsRaw?: string;
    pluginName: string | null;
    onOpenGeocache: (geocacheId: number) => void;
    onCreateWaypoint: (result: BatchGeocacheResult, autoSave: boolean) => void;
    onApplyCoordinates: (geocacheId: number, coordinatesRaw: string) => void;
}

export const BatchResultRow: React.FC<BatchResultRowProps> = ({
    result,
    originalCoordsRaw,
    onOpenGeocache,
    onCreateWaypoint,
    onApplyCoordinates
}) => {
    const pluginSummary = (result as any)?.result?.summary as string | undefined;
    const siteRateLimited = !!(result as any)?.result?.metadata?.site_rate_limited;
    const siteRetryAfterSeconds = (result as any)?.result?.metadata?.site_retry_after_seconds as number | undefined;

    return (
        <div
            style={{
                padding: '8px 12px',
                borderBottom: '1px solid var(--theia-panel-border)',
                background: result.status === 'executing' ? 'var(--theia-list-activeSelectionBackground)' :
                    result.status === 'completed' ? 'rgba(46, 204, 113, 0.1)' :
                        result.status === 'error' ? 'rgba(231, 76, 60, 0.1)' : 'transparent'
            }}
        >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                <div style={{ flex: 1 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '4px' }}>
                        <button
                            onClick={() => onOpenGeocache(result.geocacheId)}
                            className='theia-button secondary'
                            title={`Ouvrir la géocache ${result.gcCode} dans l'application`}
                            style={{ padding: '2px 6px', fontSize: '0.85em' }}
                        >
                            📖
                        </button>
                        <strong>{result.gcCode}</strong> - {result.name}
                        <div style={{ fontSize: '16px' }}>
                            {result.status === 'pending' && <StatusIcon status='pending' />}
                            {result.status === 'executing' && <StatusIcon status='running' />}
                            {result.status === 'completed' && <StatusIcon status='done' />}
                            {result.status === 'error' && <StatusIcon status='error' />}
                        </div>
                    </div>

                    {originalCoordsRaw && (
                        <div style={{ fontSize: '12px', opacity: 0.8, marginTop: '4px', padding: '4px 8px', background: 'rgba(52, 152, 219, 0.06)', borderRadius: '3px', border: '1px solid rgba(52, 152, 219, 0.3)' }}>
                            📌 <strong>Coordonnées d'origine:</strong> {originalCoordsRaw}
                        </div>
                    )}

                    {siteRateLimited && (
                        <div style={{
                            fontSize: '12px',
                            marginTop: '6px',
                            padding: '6px 8px',
                            background: 'rgba(241, 196, 15, 0.08)',
                            borderRadius: '3px',
                            border: '1px solid rgba(241, 196, 15, 0.35)'
                        }}>
                            ⚠️ <strong>Site saturé</strong> — réessayer plus tard
                            {typeof siteRetryAfterSeconds === 'number' && siteRetryAfterSeconds > 0 ? ` (~${siteRetryAfterSeconds}s)` : ''}.
                        </div>
                    )}

                    {!siteRateLimited && pluginSummary && (
                        <div style={{ fontSize: '11px', opacity: 0.7, marginTop: '6px' }}>
                            {pluginSummary}
                        </div>
                    )}

                    {result.coordinates && (
                        <div style={{ fontSize: '12px', opacity: 0.8, marginTop: '4px', padding: '4px 8px', background: 'rgba(46, 204, 113, 0.1)', borderRadius: '3px', border: '1px solid rgba(46, 204, 113, 0.3)', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px' }}>
                            <span>
                                📍 <strong>Coordonnées trouvées:</strong> {result.coordinates.formatted}
                            </span>
                            <div style={{ display: 'flex', gap: '4px', alignItems: 'center' }}>
                                <button
                                    className='theia-button secondary'
                                    onClick={() => onCreateWaypoint(result, false)}
                                    style={{ padding: '2px 6px', fontSize: '0.8em' }}
                                    title="Ouvrir le formulaire de waypoint prérempli pour ces coordonnées"
                                >
                                    ➕ Waypoint
                                </button>
                                <button
                                    className='theia-button secondary'
                                    onClick={() => onCreateWaypoint(result, true)}
                                    style={{ padding: '2px 6px', fontSize: '0.8em' }}
                                    title="Créer et valider immédiatement un waypoint avec ces coordonnées"
                                >
                                    ✅ Ajouter & valider
                                </button>
                                <button
                                    className='theia-button secondary'
                                    onClick={() => onApplyCoordinates(result.geocacheId, result.coordinates!.formatted)}
                                    style={{ padding: '2px 6px', fontSize: '0.8em' }}
                                    title="Utiliser ces coordonnées comme coordonnées corrigées de la géocache"
                                >
                                    💾 Corriger
                                </button>
                            </div>
                        </div>
                    )}

                    {result.result && result.result.results && result.result.results.length > 0 && (
                        <div style={{ marginTop: '8px' }}>
                            <div style={{ fontSize: '12px', fontWeight: 500, marginBottom: '4px' }}>📋 Résultats:</div>
                            {result.result.results.map((item: any, idx: number) => (
                                <div key={idx} style={{ fontSize: '11px', opacity: 0.7, marginBottom: '2px', paddingLeft: '8px' }}>
                                    • {item.text_output ? item.text_output.substring(0, 100) + (item.text_output.length > 100 ? '...' : '') : 'Pas de texte'}
                                </div>
                            ))}
                        </div>
                    )}

                    {result.error && (
                        <div style={{ fontSize: '12px', color: 'var(--theia-errorForeground)', marginTop: '4px', padding: '4px 8px', background: 'rgba(231, 76, 60, 0.1)', borderRadius: '3px', display: 'flex', alignItems: 'center', gap: '6px' }}>
                            <StatusIcon status='error' /> <strong>Erreur:</strong> {result.error}
                        </div>
                    )}

                    {result.executionTime && (
                        <div style={{ fontSize: '11px', opacity: 0.6, marginTop: '4px' }}>
                            ⏱️ Temps d'exécution: {result.executionTime.toFixed(0)}ms
                        </div>
                    )}
                </div>
            </div>
        </div>
    );
};
