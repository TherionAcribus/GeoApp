/**
 * Formulaire de l'atelier « Mesurer et construire » : saisie contrôlée des
 * points (DD ou DMM strict via `readPosition`), distances (m) et azimuts (°)
 * selon `requirements`, aperçu `solveGeometry` en direct, actions par
 * solution (copier, brouillon de waypoint). Aucun algorithme ici.
 */
import * as React from 'react';
import { Button } from 'geoapp-ui';
import { formatPosition, readPosition } from '../coordinate-display';
import type { Position } from '../coordinate-display';
import type { MapGeocache } from './map-layer-manager';
import {
    GEOMETRY_TOOLS,
    GeometryResult,
    GeometrySpec,
    GeometryTool,
    MAX_RANGE,
    requirements,
    solveGeometry
} from './map-geometry';
import type { Construction } from './map-geometry-layer';

export interface GeometryDraft {
    tool: GeometryTool;
    name: string;
    coords: string[];
    distances: string[];
    bearings: string[];
    /** Identifiant de l'item en cours de modification (undefined = nouvelle). */
    editingId?: string;
}

export function newDraft(): GeometryDraft {
    return { tool: 'distance', name: '', coords: ['', ''], distances: [], bearings: [] };
}

/** Texte DD complet des points calculés/saisis (10 décimales, pas d'arrondi). */
export const coordinateText = (p: Position): string => `${p.lat.toFixed(10)}, ${p.lon.toFixed(10)}`;

/** Retourne exactement n cellules (pas de tableau creux / pas de undefined). */
const denseFields = (values: string[], n: number): string[] =>
    Array.from({ length: n }, (_, i) => values[i] ?? '');

const POINT_LABELS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';

const TOOL_GROUPS: Array<{ label: string; tools: GeometryTool[] }> = [
    { label: 'Mesurer', tools: ['distance', 'bearing', 'area'] },
    { label: 'Construire', tools: ['projection', 'circle', 'midpoint'] },
    { label: 'Croiser', tools: ['circles', 'rays', 'triangulation', 'trilateration'] }
];

const TOOL_HINTS: Record<GeometryTool, string> = {
    distance: 'Longueur du trajet A→B→… en mètres réels.',
    bearing: 'Azimut A→B depuis le nord vrai, sens horaire.',
    area: 'Surface et périmètre du polygone A,B,C,…',
    projection: 'Point à distance (m) et azimut (°) de A.',
    circle: 'Cercle de centre A et de rayon donné (m).',
    circles: 'Points communs des deux cercles (centres + rayons).',
    rays: 'Croisement des deux demi-droites d’azimut.',
    midpoint: 'Point à mi-chemin de A→B sur la géodésique.',
    triangulation: 'Position estimée depuis 3 azimuts (écart max. toléré : 5 m).',
    trilateration: 'Position estimée depuis 3 distances (écart max. toléré : 5 m).'
};

/** Libellé du champ distance n°i selon l'outil (relié au point correspondant). */
function distanceLabel(tool: GeometryTool, i: number): string {
    switch (tool) {
        case 'circle': return 'Rayon (m)';
        case 'circles': return `Rayon ${POINT_LABELS[i] ?? i + 1} (m)`;
        case 'trilateration': return `Distance ${POINT_LABELS[i] ?? i + 1} (m)`;
        default: return 'Distance (m)';
    }
}

function bearingLabel(tool: GeometryTool, i: number): string {
    return tool === 'triangulation' || tool === 'rays'
        ? `Azimut ${POINT_LABELS[i] ?? i + 1} (°)`
        : 'Azimut (°)';
}

function parseNumber(text: string): number | undefined {
    const t = text.trim().replace(',', '.');
    if (!t) {
        return undefined;
    }
    const n = Number(t);
    return Number.isFinite(n) ? n : NaN;
}

function parseCoord(text: string): Position | undefined {
    const t = text.trim();
    return t ? readPosition(undefined, undefined, t) : undefined;
}

export interface DraftCheck {
    spec?: GeometrySpec;
    result?: GeometryResult;
    error?: string;
    /** Tous les champs requis sont remplis (résultat affichable ou erreur). */
    complete: boolean;
}

export function checkDraft(draft: GeometryDraft): DraftCheck {
    const req = requirements(draft.tool);
    const filled = draft.coords.map(parseCoord);
    const someEmpty = filled.some(p => !p);
    const distances = denseFields(draft.distances, req.distances).map(parseNumber);
    const bearings = denseFields(draft.bearings, req.bearings).map(parseNumber);
    // every() sur cellules denses : aucune valeur manquante ne passe.
    const numbersReady = distances.every(d => d !== undefined) && bearings.every(b => b !== undefined);
    if (someEmpty || !numbersReady) {
        // Signale seulement les saisies présentes mais illisibles.
        const badCoord = filled.some((p, i) => !p && draft.coords[i]?.trim());
        const badNum = distances.some(d => d !== undefined && Number.isNaN(d))
            || bearings.some(b => b !== undefined && Number.isNaN(b));
        return {
            complete: false,
            error: badCoord
                ? 'Un point est illisible (DD ou DMM attendu).'
                : badNum ? 'Une valeur numérique est illisible.' : undefined
        };
    }
    const spec: GeometrySpec = {
        tool: draft.tool,
        points: filled as Position[],
        distances: distances as number[],
        bearings: bearings as number[]
    };
    try {
        return { spec, result: solveGeometry(spec), complete: true };
    } catch (e) {
        return { spec, error: e instanceof Error ? e.message : String(e), complete: true };
    }
}

interface GeometryEditorProps {
    draft: GeometryDraft;
    onDraftChange: (draft: GeometryDraft) => void;
    onSave: () => void;
    onCancelEdit: () => void;
    /** index = remplacer un seul point ; undefined = saisie continue. */
    onPick: (index?: number) => void;
    /** Libellé du bouton de collecte (ex. « Replacer » quand tout est rempli). */
    pickLabel: string;
    geocaches: MapGeocache[];
    items: Construction[];
    /** Résultats résolus alignés sur `items` (sources DD des solutions). */
    results: (GeometryResult | undefined)[];
    canAddWaypoint: boolean;
    onWaypoint: (p: Position, label: string) => void;
    onCopy: (p: Position) => void;
    copyStatus: string;
}

export const GeometryEditor: React.FC<GeometryEditorProps> = props => {
    const { draft, geocaches, items, results } = props;
    const req = requirements(draft.tool);
    const check = React.useMemo(() => checkDraft(draft), [draft]);
    const listId = React.useId();

    const setTool = (tool: GeometryTool): void => {
        const nextReq = requirements(tool);
        const coords = draft.coords.slice(0, Math.max(nextReq.min, nextReq.max));
        while (coords.length < nextReq.min) {
            coords.push('');
        }
        props.onDraftChange({
            ...draft,
            tool,
            coords,
            distances: denseFields(draft.distances, nextReq.distances),
            bearings: denseFields(draft.bearings, nextReq.bearings)
        });
    };

    const setCoord = (index: number, value: string): void => {
        const coords = draft.coords.slice();
        coords[index] = value;
        props.onDraftChange({ ...draft, coords });
    };

    const setDistance = (index: number, value: string): void => {
        const distances = denseFields(draft.distances, req.distances);
        distances[index] = value;
        props.onDraftChange({ ...draft, distances });
    };

    const setBearing = (index: number, value: string): void => {
        const bearings = denseFields(draft.bearings, req.bearings);
        bearings[index] = value;
        props.onDraftChange({ ...draft, bearings });
    };

    const variablePoints = draft.tool === 'distance' || draft.tool === 'area';
    const circleSources = items.filter(it => it.spec.tool === 'circle'
        && it.spec.distances.length === 1 && it.spec.points.length === 1);

    // Sources DD : geocaches visibles + solutions des constructions existantes.
    const sources = React.useMemo(() => geocaches
        .filter(gc => Number.isFinite(gc.latitude) && Number.isFinite(gc.longitude)
            && Math.abs(gc.latitude!) <= 90 && Math.abs(gc.longitude!) <= 180)
        .slice(0, 150), [geocaches]);

    return (
        <div className="geoapp-geom-editor">
            <label className="geoapp-geom-row">
                <span>Outil</span>
                <select
                    className="geo-ui-field"
                    value={draft.tool}
                    onChange={e => setTool(e.target.value as GeometryTool)}
                >
                    {TOOL_GROUPS.map(group => (
                        <optgroup key={group.label} label={group.label}>
                            {group.tools.map(t => <option key={t} value={t}>{GEOMETRY_TOOLS[t]}</option>)}
                        </optgroup>
                    ))}
                </select>
            </label>
            <p className="geoapp-geom-hint">{TOOL_HINTS[draft.tool]}</p>

            <label className="geoapp-geom-row">
                <span>Nom</span>
                <input
                    className="geo-ui-field"
                    value={draft.name}
                    placeholder={`${GEOMETRY_TOOLS[draft.tool]} ${items.length + 1}`}
                    onChange={e => props.onDraftChange({ ...draft, name: e.target.value })}
                />
            </label>

            <datalist id={listId}>
                {sources.map(gc => (
                    <option
                        key={gc.id ?? gc.gc_code}
                        value={coordinateText({ lat: gc.latitude!, lon: gc.longitude! })}
                        label={`${gc.gc_code ?? ''} — ${gc.name ?? ''}`}
                    />
                ))}
                {items.map((it, i) => results[i]?.solutions.map((sol, j) => (
                    <option
                        key={`${it.id}-${j}`}
                        value={coordinateText(sol)}
                        label={`${it.name} — ${results[i]!.solutions.length > 1 ? `solution ${j + 1}` : 'résultat'}`}
                    />
                )))}
            </datalist>

            {draft.coords.map((value, i) => (
                <div className="geoapp-geom-point" key={i}>
                    <label className="geoapp-geom-row geoapp-geom-row--grow">
                        <span>Point {POINT_LABELS[i] ?? i + 1}</span>
                        <input
                            className="geo-ui-field"
                            list={listId}
                            value={value}
                            placeholder="48.8400, 2.3400"
                            onChange={e => setCoord(i, e.target.value)}
                            aria-label={`Point ${POINT_LABELS[i] ?? i + 1} (DD ou DMM)`}
                        />
                    </label>
                    <Button
                        variant="ghost"
                        className="geoapp-geom-iconbtn"
                        onClick={() => props.onPick(i)}
                        aria-label={`Placer le point ${POINT_LABELS[i] ?? i + 1} sur la carte`}
                        title={`Placer le point ${POINT_LABELS[i] ?? i + 1} sur la carte`}
                    >
                        <span aria-hidden="true" className="codicon codicon-location" />
                    </Button>
                    {variablePoints && draft.coords.length > req.min && (
                        <Button
                            variant="ghost"
                            className="geoapp-geom-iconbtn"
                            onClick={() => props.onDraftChange({ ...draft, coords: draft.coords.filter((_, j) => j !== i) })}
                            aria-label={`Retirer le point ${POINT_LABELS[i] ?? i + 1}`}
                            title={`Retirer le point ${POINT_LABELS[i] ?? i + 1}`}
                        >
                            <span aria-hidden="true" className="codicon codicon-close" />
                        </Button>
                    )}
                </div>
            ))}

            {(draft.tool === 'circle' || draft.tool === 'circles' || draft.tool === 'trilateration') && circleSources.length > 0 && (
                <label className="geoapp-geom-row">
                    <span>Reprendre un cercle</span>
                    <select
                        className="geo-ui-field"
                        value=""
                        disabled={draft.tool !== 'circle' && !draft.coords.some(c => !c.trim())}
                        onChange={e => {
                            const it = circleSources.find(c => c.id === e.target.value);
                            if (!it) {
                                return;
                            }
                            const slot = draft.tool === 'circle' ? 0 : draft.coords.findIndex(c => !c.trim());
                            if (slot < 0) {
                                return;
                            }
                            const coords = draft.coords.slice();
                            coords[slot] = coordinateText(it.spec.points[0]);
                            const distances = denseFields(draft.distances, req.distances);
                            distances[slot] = String(it.spec.distances[0]);
                            props.onDraftChange({ ...draft, coords, distances });
                        }}
                    >
                        <option value="">Choisir…</option>
                        {circleSources.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
                    </select>
                </label>
            )}

            {variablePoints && draft.coords.length < req.max && (
                <Button
                    variant="ghost"
                    onClick={() => props.onDraftChange({ ...draft, coords: [...draft.coords, ''] })}
                >
                    <span aria-hidden="true" className="codicon codicon-add" /> Ajouter un point
                </Button>
            )}

            {Array.from({ length: req.distances }).map((_, i) => (
                <label className="geoapp-geom-row" key={`d${i}`}>
                    <span>{distanceLabel(draft.tool, i)}</span>
                    <input
                        className="geo-ui-field"
                        type="number"
                        min={0}
                        max={MAX_RANGE}
                        step="any"
                        value={draft.distances[i] ?? ''}
                        onChange={e => setDistance(i, e.target.value)}
                        aria-label={distanceLabel(draft.tool, i)}
                    />
                </label>
            ))}

            {Array.from({ length: req.bearings }).map((_, i) => (
                <label className="geoapp-geom-row" key={`b${i}`}>
                    <span>{bearingLabel(draft.tool, i)}</span>
                    <input
                        className="geo-ui-field"
                        type="number"
                        min={0}
                        max={360}
                        step="any"
                        value={draft.bearings[i] ?? ''}
                        onChange={e => setBearing(i, e.target.value)}
                        aria-label={bearingLabel(draft.tool, i)}
                    />
                </label>
            ))}

            <div className="geoapp-geom-actions">
                <Button
                    variant="ghost"
                    onClick={() => props.onPick()}
                    title="Placer les points un à un sur la carte"
                >
                    <span aria-hidden="true" className="codicon codicon-target" /> {props.pickLabel}
                </Button>
                <Button
                    variant="secondary"
                    onClick={props.onSave}
                    disabled={!check.spec || !check.result}
                >
                    {draft.editingId ? 'Mettre à jour' : 'Ajouter'}
                </Button>
                {draft.editingId && (
                    <Button variant="ghost" onClick={props.onCancelEdit}>Annuler la modification</Button>
                )}
            </div>

            {check.error && <div className="geoapp-geom-error" role="alert">{check.error}</div>}

            {check.result && check.spec && (
                <div className="geoapp-geom-result" role="status">
                    <GeometryResultView
                        spec={check.spec}
                        result={check.result}
                        canAddWaypoint={props.canAddWaypoint}
                        onWaypoint={props.onWaypoint}
                        onCopy={props.onCopy}
                        baseLabel={draft.name || GEOMETRY_TOOLS[draft.tool]}
                    />
                </div>
            )}
            {props.copyStatus && <div className="geoapp-geom-status" role="status">{props.copyStatus}</div>}

            <div className="geoapp-geom-note">
                Points : degrés décimaux ou DMM · Nord vrai.<br />
                Distances sur sphère moyenne.
            </div>
        </div>
    );
};

function fmtMetres(m: number): string {
    return m >= 1000
        ? `${(m / 1000).toLocaleString('fr-FR', { maximumFractionDigits: 3 })} km`
        : `${m.toLocaleString('fr-FR', { maximumFractionDigits: 2 })} m`;
}

function fmtArea(m2: number): string {
    return m2 >= 10000
        ? `${(m2 / 10000).toLocaleString('fr-FR', { maximumFractionDigits: 3 })} ha`
        : `${m2.toLocaleString('fr-FR', { maximumFractionDigits: 1 })} m²`;
}

/** Libellé du point cible quand l'outil n'a pas de solution indépendante. */
function fallbackTargetLabel(tool: GeometryTool): string {
    switch (tool) {
        case 'circle': return 'Centre';
        case 'area': return 'Dernier sommet';
        case 'midpoint': return 'Milieu';
        default: return 'Arrivée';
    }
}

const GeometryResultView: React.FC<{
    spec: GeometrySpec;
    result: GeometryResult;
    canAddWaypoint: boolean;
    onWaypoint: (p: Position, label: string) => void;
    onCopy: (p: Position) => void;
    baseLabel: string;
}> = ({ spec, result, canAddWaypoint, onWaypoint, onCopy, baseLabel }) => {
    const { tool, points, distances, bearings } = spec;
    // Cibles actionnables : solutions explicites, sinon dernier point/centre.
    const targets = result.solutions.length ? result.solutions : points.slice(-1);
    return (
        <React.Fragment>
            {result.length !== undefined && (
                <div>{tool === 'area' ? 'Périmètre' : 'Distance'} : {fmtMetres(result.length)}</div>
            )}
            {result.area !== undefined && <div>Surface : {fmtArea(result.area)}</div>}
            {result.azimuth !== undefined && (
                <div>Azimut : {result.azimuth.toLocaleString('fr-FR', { maximumFractionDigits: 2 })}°</div>
            )}
            {tool === 'circle' && distances[0] !== undefined && (
                <div>Rayon : {fmtMetres(distances[0])}</div>
            )}
            {tool === 'projection' && (
                <div>
                    Distance : {fmtMetres(distances[0] ?? 0)}
                    {bearings[0] !== undefined && ` · Azimut ${bearings[0].toLocaleString('fr-FR', { maximumFractionDigits: 2 })}°`}
                </div>
            )}
            {result.maxError !== undefined && (
                <div>Estimation · écart max. {result.maxError.toLocaleString('fr-FR', { maximumFractionDigits: 2 })} m</div>
            )}
            {targets.map((p, i) => {
                const label = targets.length > 1
                    ? `${baseLabel} — solution ${i + 1}`
                    : `${baseLabel} — ${result.solutions.length ? 'résultat' : fallbackTargetLabel(tool)}`;
                return (
                    <div className="geoapp-geom-solution" key={i}>
                        <span className="geoapp-geom-solution__pos">
                            {targets.length > 1
                                ? `Solution ${i + 1} : `
                                : result.solutions.length ? '' : `${fallbackTargetLabel(tool)} : `}
                            {formatPosition(p, 'dmm')}
                        </span>
                        <Button
                            variant="ghost"
                            className="geoapp-geom-iconbtn"
                            onClick={() => onCopy(p)}
                            aria-label={`Copier ${formatPosition(p, 'dmm')}`}
                            title="Copier la position"
                        >
                            <span aria-hidden="true" className="codicon codicon-copy" />
                        </Button>
                        {canAddWaypoint && (
                            <Button
                                variant="ghost"
                                className="geoapp-geom-iconbtn"
                                onClick={() => onWaypoint(p, label)}
                                aria-label={`Préparer un waypoint à ${formatPosition(p, 'dmm')}`}
                                title="Préparer un waypoint (brouillon, rien d'enregistré)"
                            >
                                <span aria-hidden="true" className="codicon codicon-add" />
                            </Button>
                        )}
                    </div>
                );
            })}
        </React.Fragment>
    );
};

export { GeometryResultView, fmtMetres as geometryFmtMetres, fmtArea as geometryFmtArea };
