import { DEFAULT_RADIUS as R, getDistance, offset } from 'ol/sphere';
import { Position, readPosition } from '../coordinate-display';

export const GEOMETRY_TOOLS = {
    distance: 'Distance',
    bearing: 'Azimut',
    area: 'Surface',
    projection: 'Projection',
    circle: 'Cercle',
    circles: 'Intersection de cercles',
    rays: 'Intersection de directions',
    midpoint: 'Point intermédiaire',
    triangulation: 'Triangulation · 3 azimuts',
    trilateration: 'Trilatération · 3 distances'
} as const;

export type GeometryTool = keyof typeof GEOMETRY_TOOLS;
export interface GeometrySpec {
    tool: GeometryTool;
    points: Position[];
    distances: number[];
    bearings: number[];
}

export interface GeometryResult {
    solutions: Position[];
    length?: number;
    azimuth?: number;
    area?: number;
    maxError?: number;
}

export const MAX_RANGE = 1_000_000;
export const MAX_ERROR = 5;
const RAD = Math.PI / 180;
const EPS = 1e-5; // mètres

export function requirements(tool: GeometryTool) {
    const distances = { projection: 1, circle: 1, circles: 2, trilateration: 3 }[tool] ?? 0;
    const bearings = { projection: 1, rays: 2, triangulation: 3 }[tool] ?? 0;
    const min = Math.max(distances, bearings, tool === 'area' ? 3 : 0) || 2;
    return { min, max: tool === 'area' || tool === 'distance' ? 200 : min, distances, bearings };
}

function check(condition: boolean, message: string): asserts condition {
    if (!condition) {
        throw new Error(message);
    }
}

function supported(p: Position): boolean {
    return !!p && !!readPosition(p.lat, p.lon) && Math.abs(p.lat) <= 85.05112878;
}

export function metres(a: Position, b: Position): number {
    return getDistance([a.lon, a.lat], [b.lon, b.lat]);
}

/** Azimut initial depuis le nord vrai, dans le sens horaire. */
export function azimuth(a: Position, b: Position): number {
    const delta = (b.lon - a.lon) * RAD;
    const x = Math.cos(b.lat * RAD) * Math.sin(delta);
    const y = Math.cos(a.lat * RAD) * Math.sin(b.lat * RAD)
        - Math.sin(a.lat * RAD) * Math.cos(b.lat * RAD) * Math.cos(delta);
    return (Math.atan2(x, y) / RAD + 360) % 360;
}

export function destination(a: Position, distance: number, degrees: number): Position {
    const [lon, lat] = offset([a.lon, a.lat], distance, degrees * RAD);
    return { lat, lon: (lon + 540) % 360 - 180 };
}

function circles(a: Position, b: Position, r: number, s: number): Position[] {
    const d = metres(a, b);
    check(d > EPS, 'Les centres des cercles doivent être distincts.');
    check(d <= r + s + EPS && d >= Math.abs(r - s) - EPS, 'Les cercles ne se coupent pas.');
    const direction = azimuth(a, b);
    if (Math.abs(d - r - s) <= EPS || Math.abs(d - Math.abs(r - s)) <= EPS) {
        return [destination(a, r, direction + (Math.abs(s - r - d) <= EPS ? 180 : 0))];
    }
    // Demi-angle du triangle sphérique : stable même pour des rayons de quelques mètres.
    const sin = (m: number) => Math.sin(m / R);
    const t = (r + s + d) / 2;
    const angle = 2 * Math.atan2(Math.sqrt(sin(t - r) * sin(t - d)), Math.sqrt(sin(t) * sin(t - s))) / RAD;
    return [destination(a, r, direction - angle), destination(a, r, direction + angle)];
}

type XY = [number, number];
type Equation = [number, number, number];

/** Projection gnomonique locale : les arcs de grand cercle deviennent des droites. */
function plane(origin: Position, p: Position): XY {
    const angle = azimuth(origin, p) * RAD;
    const scale = R * Math.tan(metres(origin, p) / R);
    return [scale * Math.sin(angle), scale * Math.cos(angle)];
}

function leastSquares(rows: Equation[]): XY {
    let xx = 0, xy = 0, yy = 0, xz = 0, yz = 0;
    for (const [x, y, z] of rows) {
        xx += x * x;
        xy += x * y;
        yy += y * y;
        xz += x * z;
        yz += y * z;
    }
    const det = xx * yy - xy * xy;
    check(det > 1e-10 * (xx + yy) ** 2, 'Repères alignés ou directions trop proches pour une solution fiable.');
    return [(yy * xz - xy * yz) / det, (xx * yz - xy * xz) / det];
}

function solveDirections(points: Position[], bearings: number[]): Position {
    const origin = points[0];
    const rows = points.map((p, i): Equation => {
        const [x, y] = plane(origin, p);
        const [u, v] = plane(origin, destination(p, 1000, bearings[i]));
        const norm = Math.hypot(u - x, v - y);
        const nx = (v - y) / norm, ny = (x - u) / norm;
        return [nx, ny, nx * x + ny * y];
    });
    const [east, north] = leastSquares(rows);
    return destination(origin, R * Math.atan(Math.hypot(east, north) / R), Math.atan2(east, north) / RAD);
}

function solveRanges(points: Position[], distances: number[]): Position {
    // Initialisation par différence des distances au carré, puis ajustement
    // sur les distances sphériques et non sur les mètres de la carte.
    const [east, north] = leastSquares(points.slice(1).map((p, i): Equation => {
        const d = metres(points[0], p);
        const angle = azimuth(points[0], p) * RAD;
        return [Math.sin(angle), Math.cos(angle), (d * d + distances[0] ** 2 - distances[i + 1] ** 2) / (2 * d)];
    }));
    let guess = destination(points[0], Math.hypot(east, north), Math.atan2(east, north) / RAD);
    for (let n = 0; n < 20; n++) {
        const [dx, dy] = leastSquares(points.map((p, i): Equation => {
            const angle = azimuth(guess, p) * RAD;
            return [Math.sin(angle), Math.cos(angle), metres(guess, p) - distances[i]];
        }));
        const step = Math.hypot(dx, dy);
        if (step < EPS) {
            return guess;
        }
        guess = destination(guess, step, Math.atan2(dx, dy) / RAD);
    }
    throw new Error('Les distances ne donnent pas de solution stable.');
}

function surface(points: Position[]): number {
    const origin = points[0];
    const vertices = points.map(p => plane(origin, p));
    const side = (a: XY, b: XY, c: XY): number =>
        (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
    let excess = 0;
    for (let i = 0; i < vertices.length; i++) {
        const a = vertices[i], b = vertices[(i + 1) % vertices.length];
        for (let j = i + 2; j < vertices.length; j++) {
            if (i === 0 && j === vertices.length - 1) {
                continue;
            }
            const c = vertices[j], d = vertices[(j + 1) % vertices.length];
            if ([0, 1].some(k => Math.max(a[k], b[k]) < Math.min(c[k], d[k])
                || Math.min(a[k], b[k]) > Math.max(c[k], d[k]))) {
                continue;
            }
            check(side(a, b, c) * side(a, b, d) > 0 || side(c, d, a) * side(c, d, b) > 0,
                'Le contour se croise. Corrigez les sommets.');
        }
        // Excès sphérique signé du triangle (origine, a, b), en coordonnées
        // unitaires locales. Le signe conserve les creux des polygones concaves.
        const u = Math.hypot(R, ...a), v = Math.hypot(R, ...b);
        excess += 2 * Math.atan2(a[0] * b[1] - a[1] * b[0],
            (u + R) * (v + R) + a[0] * b[0] + a[1] * b[1]);
    }
    const area = Math.abs(excess) * R * R;
    check(area > 1e-4, 'Surface nulle : choisissez des sommets non alignés.');
    return area;
}

/** Calculs locaux sur la sphère moyenne d’OpenLayers. Les erreurs sont affichables telles quelles. */
export function solveGeometry(spec: GeometrySpec): GeometryResult {
    const { tool, points, distances, bearings } = spec;
    check(Object.prototype.hasOwnProperty.call(GEOMETRY_TOOLS, tool), 'Outil inconnu.');
    const req = requirements(tool);
    check(Array.isArray(points) && points.length >= req.min && points.length <= req.max && points.every(supported),
        'Vérifiez les points et les limites de la carte (±85,05°).');
    check(Array.isArray(distances) && distances.length === req.distances
        && distances.every(d => Number.isFinite(d) && d > 0 && d <= MAX_RANGE),
        'Distance attendue : plus de 0 et jusqu’à 1 000 000 m.');
    check(Array.isArray(bearings) && bearings.length === req.bearings
        && bearings.every(b => Number.isFinite(b) && b >= 0 && b <= 360),
        'Azimut attendu : de 0 à 360°.');
    const [a, b] = points;
    let length = 0;
    for (let i = 1; i < points.length; i++) {
        const segment = metres(points[i - 1], points[i]);
        check(segment > EPS && (tool === 'distance' || points.slice(0, i).every(p => metres(p, points[i]) > EPS)),
            'Choisissez des points distincts.');
        check(metres(a, points[i]) <= 2 * MAX_RANGE + EPS, 'Construction locale : restez à moins de 2 000 km du départ.');
        length += segment;
    }
    const result: GeometryResult = { solutions: [] };
    switch (tool) {
        case 'distance':
            result.length = length;
            break;
        case 'area':
            result.area = surface(points);
            result.length = length + metres(points[points.length - 1], a);
            break;
        case 'bearing':
            result.azimuth = azimuth(a, b);
            result.length = length;
            break;
        case 'projection':
            result.solutions = [destination(a, distances[0], bearings[0])];
            break;
        case 'midpoint':
            result.solutions = [destination(a, length / 2, azimuth(a, b))];
            break;
        case 'circle':
        case 'circles':
        case 'trilateration':
            check(points.every((p, i) => Math.abs(p.lat) + distances[i] / R / RAD <= 85.05112878),
                'Le cercle dépasse les limites de la carte.');
            if (tool === 'circles') {
                result.solutions = circles(a, b, distances[0], distances[1]);
            } else if (tool === 'trilateration') {
                const p = solveRanges(points, distances);
                result.maxError = Math.max(...points.map((q, i) => Math.abs(metres(q, p) - distances[i])));
                result.solutions = [p];
            }
            break;
        case 'rays':
        case 'triangulation': {
            const p = solveDirections(points, bearings);
            const errors = points.map((q, i) => {
                const d = metres(q, p);
                const angle = (azimuth(q, p) - bearings[i]) * RAD;
                check(d > EPS && d <= MAX_RANGE + EPS && Math.cos(angle) > 0,
                    'Pas de croisement en avant des repères à moins de 1 000 km.');
                return Math.abs(R * Math.asin(Math.sin(d / R) * Math.sin(angle)));
            });
            result.solutions = [p];
            if (tool === 'triangulation') {
                result.maxError = Math.max(...errors);
            }
            break;
        }
    }
    check(result.maxError === undefined || result.maxError <= MAX_ERROR,
        'Contraintes incompatibles : écart supérieur à 5 m.');
    check(result.solutions.every(supported), 'Le résultat dépasse les limites de la carte.');
    return result;
}
