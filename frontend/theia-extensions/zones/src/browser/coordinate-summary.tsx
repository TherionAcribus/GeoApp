import * as React from 'react';
import { Button, IconButton } from 'geoapp-ui';
import { GeocacheDto } from './geocache-details-types';
import { calculateDistance } from './map/map-utils';
import { MapSearchTarget } from './map/map-geocoding';
import { Format, Position, formatPosition, positionsFor } from './coordinate-display';
import '../../src/browser/style/coordinate-summary.css';

export interface CoordinateSummaryProps {
    geocacheData: GeocacheDto;
    gcCode?: string;
    isSendingToGC: boolean;
    onPushCorrectedCoordinates: () => Promise<void>;
    onOpenExternalUrl?: (url: string) => void;
    /** Affiche un point (ou la comparaison corrigées/publiées) sur la carte générale GeoApp. */
    onShowTarget?: (target: MapSearchTarget) => void | Promise<void>;
    /** Passe en mode édition (pré-rempli par l'éditeur parent). */
    onEdit: () => void;
}

interface ExternalMap {
    label: string;
    url: (p: Position) => string;
}

const EXTERNAL_MAPS: ExternalMap[] = [
    { label: 'Google Maps', url: p => `https://www.google.com/maps?q=${p.lat.toFixed(6)},${p.lon.toFixed(6)}` },
    { label: 'OpenStreetMap', url: p => `https://www.openstreetmap.org/?mlat=${p.lat.toFixed(6)}&mlon=${p.lon.toFixed(6)}#map=17/${p.lat.toFixed(6)}/${p.lon.toFixed(6)}` },
    { label: 'Waze', url: p => `https://www.waze.com/ul?ll=${p.lat.toFixed(6)},${p.lon.toFixed(6)}&navigate=yes` },
];

/** Copie `text` dans le presse-papiers (fallback execCommand hors contexte sécurisé). */
async function copyTextToClipboard(text: string): Promise<boolean> {
    try {
        await navigator.clipboard.writeText(text);
        return true;
    } catch {
        const active = document.activeElement as HTMLElement | null;
        const ta = document.createElement('textarea');
        try {
            ta.value = text;
            ta.style.position = 'fixed';
            ta.style.opacity = '0';
            document.body.appendChild(ta);
            ta.select();
            return document.execCommand('copy');
        } catch {
            return false;
        } finally {
            if (ta.parentNode) {
                document.body.removeChild(ta);
            }
            active?.focus({ preventScroll: true });
        }
    }
}

function formatDistance(km: number): string {
    return km < 1 ? `${Math.round(km * 1000)} m` : `${km.toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} km`;
}

interface PositionRowProps {
    kind: 'corrected' | 'published';
    label: string;
    position?: Position;
    /** Texte brut affiché tel quel quand la position n'est pas analysable. */
    rawText?: string;
    format: Format;
    gcCode?: string;
    onCopy: (text: string) => void;
    onExternal: (url: string) => void;
    onShowTarget?: (target: MapSearchTarget) => void | Promise<void>;
    onError: (message: string) => void;
}

const PositionRow: React.FC<PositionRowProps> = ({
    kind, label, position, rawText, format, gcCode, onCopy, onExternal, onShowTarget, onError
}) => {
    const hasContent = Boolean(position || rawText?.trim());
    const shown = position ? formatPosition(position, format) : (rawText?.trim() || 'Non renseignées');
    const targetLabel = gcCode ? `${gcCode} · ${label}` : label;
    const showTarget = async (): Promise<void> => {
        if (!position || !onShowTarget) {
            return;
        }
        try {
            await onShowTarget({ latitude: position.lat, longitude: position.lon, label: targetLabel });
        } catch {
            onError('Carte GeoApp indisponible');
        }
    };
    return (
        <div className={`geoapp-coord-row geoapp-coord-row--${kind}`}>
            <span className='geoapp-coord-row__label'>
                {kind === 'corrected' && position ? <span className='codicon codicon-check geoapp-coord-row__check' aria-hidden='true' /> : undefined}
                {label}
            </span>
            <span className={`geoapp-coord-row__value${position ? '' : ' geoapp-coord-row__value--raw'}`} data-selectable='true'>{shown}</span>
            {hasContent ? (
            <span className='geoapp-coord-row__actions'>
                <IconButton
                    icon='codicon-copy'
                    label={`Copier les coordonnées ${label} (${shown})`}
                    onClick={() => onCopy(shown)}
                />
                {position && onShowTarget ? (
                    <IconButton
                        icon='codicon-map'
                        label={`Afficher ${targetLabel} sur la carte GeoApp`}
                        onClick={() => { void showTarget(); }}
                    />
                ) : undefined}
                {position ? (
                    <select
                        className='geo-ui-field geoapp-coord-row__external'
                        aria-label={`Ouvrir ${label} dans une carte externe`}
                        value=''
                        onChange={e => {
                            const idx = Number(e.target.value);
                            e.target.value = '';
                            const map = EXTERNAL_MAPS[idx];
                            if (map) {
                                onExternal(map.url(position));
                            }
                        }}
                    >
                        <option value='' disabled>Carte externe…</option>
                        {EXTERNAL_MAPS.map((m, i) => <option key={m.label} value={i}>{m.label}</option>)}
                    </select>
                ) : undefined}
            </span>
            ) : undefined}
        </div>
    );
};

export const CoordinateSummary: React.FC<CoordinateSummaryProps> = ({
    geocacheData,
    gcCode,
    isSendingToGC,
    onPushCorrectedCoordinates,
    onOpenExternalUrl,
    onShowTarget,
    onEdit
}) => {
    const [format, setFormat] = React.useState<Format>('dmm');
    const [feedback, setFeedback] = React.useState<{ token: number; text: string } | undefined>(undefined);
    const feedbackTimer = React.useRef<number | undefined>(undefined);
    React.useEffect(() => () => window.clearTimeout(feedbackTimer.current), []);

    const { corrected, published } = positionsFor(geocacheData);
    const isCorrected = geocacheData.is_corrected === true;

    const say = (text: string): void => {
        window.clearTimeout(feedbackTimer.current);
        const token = Date.now();
        setFeedback({ token, text });
        feedbackTimer.current = window.setTimeout(() => {
            setFeedback(prev => (prev?.token === token ? undefined : prev));
        }, 4000);
    };

    const onCopy = (text: string): void => {
        void copyTextToClipboard(text).then(ok => {
            say(ok ? `Copié : ${text}` : 'Copie impossible dans ce contexte');
        });
    };

    const onExternal = (url: string): void => {
        if (onOpenExternalUrl) {
            onOpenExternalUrl(url);
        } else {
            window.open(url, '_blank', 'noopener,noreferrer');
        }
    };

    const compareOnMap = async (): Promise<void> => {
        if (!corrected || !published || !onShowTarget) {
            return;
        }
        try {
            const same = corrected.lat === published.lat && corrected.lon === published.lon;
            const label = same
                ? (gcCode ? `${gcCode} · Corrigées = Publiées` : 'Corrigées = Publiées')
                : (gcCode ? `${gcCode} · Corrigées` : 'Corrigées');
            await onShowTarget({
                latitude: corrected.lat,
                longitude: corrected.lon,
                label,
                bbox: same ? undefined : [
                    Math.min(corrected.lon, published.lon),
                    Math.min(corrected.lat, published.lat),
                    Math.max(corrected.lon, published.lon),
                    Math.max(corrected.lat, published.lat)
                ],
                comparison: same ? undefined : {
                    latitude: published.lat,
                    longitude: published.lon,
                    label: gcCode ? `${gcCode} · Publiées` : 'Publiées'
                }
            });
        } catch {
            say('Carte GeoApp indisponible');
        }
    };

    const distanceKm = corrected && published
        ? calculateDistance(published.lon, published.lat,
 corrected.lon, corrected.lat)
        : undefined;
    const isMystery = /^(mystery|unknown)( cache)?$/i.test(geocacheData.type?.trim() ?? '');
    const rawCurrent = geocacheData.coordinates_raw;
    const rawOriginal = geocacheData.original_coordinates_raw;
    // Sans correction la référence publiée lit le texte courant puis l'original.
    const rawPublished = isCorrected ? rawOriginal : (rawCurrent ?? rawOriginal);

    return (
        <div className='geoapp-coord'>
            <div className='geoapp-coord__head'>
                <label className='geoapp-coord__format'>
                    Format des coordonnées
                    <select
                        className='geo-ui-field'
                        value={format}
                        onChange={e => setFormat(e.target.value as Format)}
                    >
                        <option value='dmm'>Géocaching (DMM)</option>
                        <option value='dd'>Décimal (DD)</option>
                        <option value='dms'>Degrés, minutes, secondes (DMS)</option>
                    </select>
                </label>
            </div>

            <div className='geoapp-coord__rows'>
                {isCorrected ? (
                    <PositionRow
                        kind='corrected' label='Corrigées' position={corrected} rawText={rawCurrent}
                        format={format} gcCode={gcCode} onCopy={onCopy} onExternal={onExternal}
                        onShowTarget={onShowTarget} onError={say}
                    />
                ) : undefined}
                <PositionRow
                    kind='published' label='Publiées' position={published} rawText={rawPublished}
                    format={format} gcCode={gcCode} onCopy={onCopy} onExternal={onExternal}
                    onShowTarget={onShowTarget} onError={say}
                />
            </div>

            {distanceKm !== undefined ? (
                <div
                    className={`geoapp-coord__distance${isMystery && distanceKm > 3.2 ? ' geoapp-coord__distance--warning' : ''}`}
                    title={isMystery && distanceKm > 3.2
                        ? "Attention : Geocaching.com exige que les coordonnées affichées d'une mystery soient à moins de 3,2 km de la position finale"
                        : 'Distance entre les coordonnées publiées et corrigées'}
                >
                    <span className='codicon codicon-arrow-right' aria-hidden='true' />
                    <span>
                        Écart à vol d’oiseau : <strong>{formatDistance(distanceKm)}</strong>
                        {isMystery && distanceKm > 3.2 ? ' — au-delà de la limite des 3,2 km' : ''}
                    </span>
                </div>
            ) : undefined}

            {corrected && published && onShowTarget ? (
                <Button variant='ghost' className='geoapp-coord__compare' onClick={() => { void compareOnMap(); }}>
                    <span className='codicon codicon-diff' aria-hidden='true' /> Comparer sur la carte
                </Button>
            ) : undefined}

            <div className='geoapp-coord__footer'>
                <Button variant='secondary' onClick={onEdit}>
                    {isCorrected ? 'Modifier' : 'Corriger'}
                </Button>
                {isCorrected && corrected ? (
                    <Button
                        variant='ghost'
                        disabled={isSendingToGC}
                        title='Envoyer les coordonnées corrigées vers Geocaching.com'
                        onClick={() => { void onPushCorrectedCoordinates(); }}
                    >
                        {isSendingToGC ? (
                            <><span className='codicon codicon-loading codicon-modifier-spin' aria-hidden='true' /> Envoi…</>
                        ) : (
                            <><span className='codicon codicon-cloud-upload' aria-hidden='true' /> Envoyer vers GC.com{gcCode ? ` (${gcCode})` : ''}</>
                        )}
                    </Button>
                ) : undefined}
            </div>

            <span className='geoapp-coord__feedback' aria-live='polite'>{feedback?.text ?? ''}</span>
        </div>
    );
};
