import * as React from 'react';
import { ConfirmDialog } from '@theia/core/lib/browser';
import { GeocacheDto } from './geocache-details-types';
import { parseFlexibleGCCoords } from './geocache-details-utils';
import { CoordinateSummary } from './coordinate-summary';
import { MapSearchTarget } from './map/map-geocoding';
import { formatPosition, readPosition } from './coordinate-display';
import '../../src/browser/style/geocache-details-header.css';

export interface CoordinatesEditorProps {
    geocacheData: GeocacheDto;
    gcCode?: string;
    onSaveCoordinates: (coordinatesRaw: string) => Promise<void>;
    onResetCoordinates: () => Promise<void>;
    onPushCorrectedCoordinates: () => Promise<void>;
    /** Ouverture des liens externes (les cartes en ligne sont forcées en fenêtre externe). */
    onOpenExternalUrl?: (url: string) => void;
    /** Affiche un point ou la comparaison corrigées/publiées sur la carte générale GeoApp. */
    onShowTarget?: (target: MapSearchTarget) => void | Promise<void>;
}

export const CoordinatesEditor: React.FC<CoordinatesEditorProps> = ({
    geocacheData,
    gcCode,
    onSaveCoordinates,
    onResetCoordinates,
    onPushCorrectedCoordinates,
    onOpenExternalUrl,
    onShowTarget
}) => {
    const [isEditing, setIsEditing] = React.useState(false);
    const [editedCoords, setEditedCoords] = React.useState('');
    const [initialCoords, setInitialCoords] = React.useState('');
    const [isSendingToGC, setIsSendingToGC] = React.useState(false);

    const originalPosition = readPosition(geocacheData.original_latitude, geocacheData.original_longitude, geocacheData.original_coordinates_raw);
    const originalCoords = geocacheData.original_coordinates_raw?.trim() || (originalPosition ? formatPosition(originalPosition, 'dmm') : '');
    const isCorrected = geocacheData.is_corrected === true;

    const coordsError = React.useMemo(() => {
        const v = editedCoords.trim();
        if (!v) { return null; }
        const parsed = parseFlexibleGCCoords(v);
        if (!parsed) {
            return 'Format attendu : N 48° 51.402 E 002° 21.048';
        }
        if (!readPosition(undefined, undefined, v)) {
            return 'Coordonnées hors limites (latitude ±90°, longitude ±180°)';
        }
        return null;
    }, [editedCoords]);
    const canSave = editedCoords.trim().length > 0 && !coordsError && editedCoords.trim() !== initialCoords.trim();

    const startEdit = () => {
        const numeric = readPosition(geocacheData.latitude, geocacheData.longitude);
        const initial = geocacheData.coordinates_raw || (numeric ? formatPosition(numeric, 'dmm') : '');
        setInitialCoords(initial);
        setEditedCoords(initial);
        setIsEditing(true);
    };

    const cancelEdit = () => {
        setIsEditing(false);
        setEditedCoords('');
    };

    const saveCoordinates = async () => {
        try {
            await onSaveCoordinates(editedCoords);
            setIsEditing(false);
        } catch (e) {
            console.error('Save coordinates error', e);
        }
    };

    const resetToOriginal = async () => {
        const confirmed = await new ConfirmDialog({
            title: 'Revenir aux coordonnées originales',
            msg: 'Les coordonnées corrigées seront supprimées et les coordonnées originales restaurées. Continuer ?',
            ok: 'Réinitialiser',
            cancel: 'Annuler'
        }).open();
        if (!confirmed) { return; }
        try {
            await onResetCoordinates();
            setIsEditing(false);
        } catch (e) {
            console.error('Reset coordinates error', e);
        }
    };

    const sendToGeocaching = async () => {
        setIsSendingToGC(true);
        try {
            await onPushCorrectedCoordinates();
        } catch (e) {
            console.error('sendToGeocaching error', e);
        } finally {
            setIsSendingToGC(false);
        }
    };

    return (
        <div style={{ display: 'grid', gap: 12 }}>
            {!isEditing && (
                <CoordinateSummary
                    geocacheData={geocacheData}
                    gcCode={gcCode}
                    isSendingToGC={isSendingToGC}
                    onPushCorrectedCoordinates={sendToGeocaching}
                    onOpenExternalUrl={onOpenExternalUrl}
                    onShowTarget={onShowTarget}
                    onEdit={startEdit}
                />
            )}

            {isEditing && (
                <div>
                    <div style={{ marginBottom: 8 }}>
                        <strong>Modifier les coordonnées</strong>
                    </div>
                    <input
                        type="text"
                        aria-label='Coordonnées corrigées'
                        value={editedCoords}
                        onChange={(e) => setEditedCoords(e.target.value)}
                        onKeyDown={(e) => {
                            if (e.key === 'Enter' && canSave) {
                                void saveCoordinates();
                            } else if (e.key === 'Escape') {
                                cancelEdit();
                            }
                        }}
                        placeholder="N 48° 51.402 E 002° 21.048"
                        style={{
                            width: '100%',
                            boxSizing: 'border-box',
                            padding: 8,
                            backgroundColor: 'var(--theia-input-background)',
                            color: 'var(--theia-input-foreground)',
                            border: `1px solid ${coordsError ? 'var(--theia-inputValidation-errorBorder)' : 'var(--theia-input-border)'}`,
                            borderRadius: 4,
                            fontFamily: 'monospace',
                            fontSize: 14
                        }}
                    />
                    {coordsError && (
                        <div role='alert' style={{ fontSize: 11, color: 'var(--theia-inputValidation-errorForeground)', marginTop: 2 }}>
                            {coordsError}
                        </div>
                    )}

                    {originalCoords && (
                        <div style={{ marginTop: 8 }}>
                            <div style={{ opacity: 0.7, fontSize: 12, marginBottom: 4 }}>Coordonnées originales (référence)</div>
                            <div style={{
                                padding: 8,
                                backgroundColor: 'var(--theia-editor-background)',
                                borderRadius: 4,
                                fontFamily: 'monospace',
                                fontSize: 13,
                                opacity: 0.8
                            }}>
                                {originalCoords}
                            </div>
                        </div>
                    )}

                    <div style={{ display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
                        <button
                            onClick={saveCoordinates}
                            disabled={!canSave}
                            style={{
                                padding: '6px 16px',
                                backgroundColor: 'var(--theia-button-background)',
                                color: 'var(--theia-button-foreground)',
                                border: 'none',
                                borderRadius: 4,
                                cursor: canSave ? 'pointer' : 'not-allowed',
                                opacity: canSave ? 1 : 0.5
                            }}
                        >
                            Enregistrer
                        </button>
                        <button
                            onClick={cancelEdit}
                            style={{
                                padding: '6px 16px',
                                backgroundColor: 'var(--theia-secondaryButton-background)',
                                color: 'var(--theia-secondaryButton-foreground)',
                                border: 'none',
                                borderRadius: 4,
                                cursor: 'pointer'
                            }}
                        >
                            Annuler
                        </button>
                        {isCorrected && originalCoords && (
                            <button
                                onClick={resetToOriginal}
                                style={{
                                    padding: '6px 16px',
                                    backgroundColor: 'var(--theia-editorWarning-foreground)',
                                    color: 'var(--theia-editor-background)',
                                    border: 'none',
                                    borderRadius: 4,
                                    cursor: 'pointer',
                                    marginLeft: 'auto'
                                }}
                            >
                                Revenir aux coordonnées originales
                            </button>
                        )}
                    </div>
                </div>
            )}
        </div>
    );
};
