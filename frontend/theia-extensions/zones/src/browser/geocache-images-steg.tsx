// Stéganographie des images de la galerie (spec : documentation/steganographie-spec.md).
// Résultat du plugin `steg_image_analyzer` rangé dans `detected_features.steg_image_analyzer`,
// badge STEG et section de l'inspecteur.

import * as React from 'react';
import type { GeocacheImageV2Dto } from './geocache-images-panel';

/** Seuil à partir duquel un résultat mérite l'attention (badge STEG). Même valeur que le backend. */
export const STEG_NOTABLE_RELEVANCE = 50;
/** En dessous, un résultat n'est pas affiché (spec § 8.3). */
export const STEG_DISPLAY_RELEVANCE = 40;

/** Où ouvrir l'atelier pour vérifier un indice. */
export interface StegWorkshopTarget {
    tab?: 'planes' | 'colors' | 'extract';
    view?: { t: string; c?: string; bit?: number };
    extract?: Record<string, unknown>;
    frame?: number;
}

export interface StegFinding {
    kind: string;
    title: string;
    relevance: number;
    detail: string;
    preview: string;
    offset: number | null;
    length: number | null;
    file_type: string | null;
    coordinates: { formatted?: string } | null;
    workshop: StegWorkshopTarget | null;
}

export interface StegFeature {
    summary: string;
    analyzed_at: string;
    analysis_mode: string;
    origin: string | null;
    format: string | null;
    width: number | null;
    height: number | null;
    byte_size: number | null;
    best_relevance: number;
    findings: StegFinding[];
    warnings: string[];
    notes: string[];
}

export const getStegFeature = (img: GeocacheImageV2Dto | null | undefined): StegFeature | null => {
    const features = img?.detected_features;
    if (!features || typeof features !== 'object') {
        return null;
    }
    const feature = (features as Record<string, unknown>).steg_image_analyzer;
    return feature && typeof feature === 'object' ? feature as StegFeature : null;
};

export const hasNotableStegFeature = (img: GeocacheImageV2Dto | null | undefined): boolean =>
    (getStegFeature(img)?.best_relevance ?? 0) >= STEG_NOTABLE_RELEVANCE;

const asNumber = (value: unknown): number | null => (typeof value === 'number' && Number.isFinite(value) ? value : null);
const asStrings = (value: unknown): string[] => (Array.isArray(value) ? value.filter((v): v is string => typeof v === 'string') : []);

/** Construit la valeur à ranger dans `detected_features` depuis le résultat du plugin (une image). */
export const buildStegFeature = (result: any): StegFeature => {
    const image = Array.isArray(result?.images) && result.images.length ? result.images[0] : {};
    const findings: StegFinding[] = (Array.isArray(image.findings) ? image.findings : [])
        .filter((f: any) => asNumber(f?.relevance) !== null && f.relevance >= STEG_DISPLAY_RELEVANCE)
        .map((f: any) => ({
            kind: String(f.kind ?? ''),
            title: String(f.title ?? ''),
            relevance: f.relevance,
            detail: String(f.detail ?? ''),
            preview: String(f.preview ?? '').slice(0, 2000),
            offset: asNumber(f.offset),
            length: asNumber(f.length),
            file_type: typeof f.file_type === 'string' ? f.file_type : null,
            coordinates: f.coordinates && typeof f.coordinates === 'object' ? { formatted: f.coordinates.formatted } : null,
            workshop: workshopTarget(String(f.kind ?? ''), f.data && typeof f.data === 'object' ? f.data : {}),
        }));
    return {
        summary: String(result?.summary ?? ''),
        analyzed_at: new Date().toISOString(),
        analysis_mode: String(image.analysis_mode ?? 'rapide'),
        origin: typeof image.origin === 'string' ? image.origin : null,
        format: typeof image.format === 'string' ? image.format : null,
        width: asNumber(image.width),
        height: asNumber(image.height),
        byte_size: asNumber(image.byte_size),
        best_relevance: asNumber(image.best_relevance) ?? 0,
        findings,
        warnings: asStrings(image.warnings),
        notes: asStrings(image.notes),
    };
};

/** Vue de l'atelier qui montre l'indice (``null`` si l'atelier n'apporte rien). */
const workshopTarget = (kind: string, data: Record<string, any>): StegWorkshopTarget | null => {
    if ((kind === 'structured_plane' || kind === 'qr_code') && typeof data.channel === 'string' && typeof data.bit === 'number') {
        return { tab: 'planes', view: { t: 'bitplane', c: data.channel, bit: data.bit } };
    }
    if (kind === 'hidden_under_alpha') {
        return { tab: 'planes', view: { t: 'alpha_reveal' } };
    }
    if (kind === 'color_anomaly') {
        return { tab: 'colors' };
    }
    if (kind === 'stylesuxx_signature') {
        return { tab: 'extract', extract: { preset: 'stylesuxx' } };
    }
    if (data.lsb && typeof data.lsb === 'object') {
        return { tab: 'extract', extract: data.lsb, frame: typeof data.lsb.frame === 'number' ? data.lsb.frame : 0 };
    }
    return null;
};

/** Un résultat qui correspond à des octets du fichier peut être extrait. */
export const isExtractableFinding = (finding: StegFinding): boolean =>
    finding.offset !== null && (finding.kind === 'embedded_file' || finding.kind === 'trailing_data');

const ANALYSIS_MODE_LABELS: Record<string, string> = {
    rapide: 'rapide',
    approfondi: 'approfondi',
    personnalise: 'personnalisé',
};

const ORIGIN_LABELS: Record<string, string> = {
    original: 'version la plus grande (téléchargée)',
    stored: 'fichier stocké',
    remote: 'URL d\'origine',
};

/** Pertinence en mots : ce n'est pas une probabilité, on n'affiche pas de pourcentage. */
const relevanceLabel = (relevance: number): { label: string; tone: string } => {
    if (relevance >= 90) { return { label: 'très fort', tone: 'danger' }; }
    if (relevance >= 70) { return { label: 'fort', tone: 'warning' }; }
    if (relevance >= STEG_NOTABLE_RELEVANCE) { return { label: 'à voir', tone: 'accent' }; }
    return { label: 'faible', tone: 'neutral' };
};

export interface StegInspectorSectionProps {
    feature: StegFeature;
    disabled: boolean;
    onExtract: (finding: StegFinding) => void;
    onOpenWorkshop: (target: StegWorkshopTarget) => void;
}

export const StegInspectorSection: React.FC<StegInspectorSectionProps> = ({ feature, disabled, onExtract, onOpenWorkshop }) => {
    const origin = feature.origin ? ORIGIN_LABELS[feature.origin] ?? feature.origin : null;
    const facts = [
        feature.format,
        feature.width && feature.height ? `${feature.width} × ${feature.height}` : null,
        origin ? `analysé : ${origin}` : null,
        feature.analysis_mode ? `mode ${ANALYSIS_MODE_LABELS[feature.analysis_mode] ?? feature.analysis_mode}` : null,
    ].filter(Boolean).join(' · ');
    return (
        <div className='geoapp-images-field geoapp-steg'>
            <label>Stégano</label>
            <div className='geoapp-steg-summary'>{feature.summary}</div>
            {facts ? <div className='geoapp-steg-facts'>{facts}</div> : undefined}
            {feature.warnings.map(warning => (
                <div key={warning} className='geoapp-steg-warning'>
                    <span className='codicon codicon-warning' /> {warning}
                </div>
            ))}
            {feature.findings.map((finding, index) => {
                const level = relevanceLabel(finding.relevance);
                return (
                    <div key={`${finding.kind}-${finding.offset ?? index}-${index}`} className='geoapp-steg-finding'>
                        <div className='geoapp-steg-finding-head'>
                            <span className={`geoapp-images-badge geoapp-images-badge--${level.tone}`} title={`Pertinence ${finding.relevance}/100 (indication de classement)`}>
                                {level.label}
                            </span>
                            <strong>{finding.title}</strong>
                        </div>
                        {finding.coordinates?.formatted ? (
                            <div className='geoapp-steg-coords'>
                                <span className='codicon codicon-location' /> {finding.coordinates.formatted}
                            </div>
                        ) : undefined}
                        {finding.detail ? <div className='geoapp-steg-detail'>{finding.detail}</div> : undefined}
                        {finding.preview ? <pre className='geoapp-steg-preview'>{finding.preview}</pre> : undefined}
                        {finding.workshop ? (
                            <button
                                className='theia-button secondary'
                                type='button'
                                onClick={() => onOpenWorkshop(finding.workshop as StegWorkshopTarget)}
                                title="Ouvrir l'atelier stégano à l'endroit de l'indice"
                            >
                                <span className='codicon codicon-eye' /> Voir dans l'atelier
                            </button>
                        ) : undefined}
                        {isExtractableFinding(finding) ? (
                            <button
                                className='theia-button secondary'
                                type='button'
                                disabled={disabled}
                                onClick={() => onExtract(finding)}
                                title={`Enregistrer les octets trouvés à partir de l'octet ${finding.offset}`}
                            >
                                <span className='codicon codicon-desktop-download' /> Extraire
                            </button>
                        ) : undefined}
                    </div>
                );
            })}
            {feature.notes.length ? (
                <ul className='geoapp-steg-notes'>
                    {feature.notes.map(note => <li key={note}>{note}</li>)}
                </ul>
            ) : undefined}
        </div>
    );
};
