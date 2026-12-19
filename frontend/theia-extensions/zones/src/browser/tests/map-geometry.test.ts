import * as assert from 'assert/strict';
import type { Position } from '../coordinate-display';
import { GeometryTool, solveGeometry } from '../map/map-geometry';

const origin = { lat: 0, lon: 0 };
const west = { lat: 0, lon: -1 };
const east = { lat: 0, lon: 1 };
const south = { lat: -1, lon: 0 };
const north = { lat: 1, lon: 0 };
const degree = 111195.0802335329; // arc de 1° sur la sphère moyenne

function solve(tool: GeometryTool, points: Position[], distances: number[] = [], bearings: number[] = []) {
    return solveGeometry({ tool, points, distances, bearings });
}

function near(value: number, expected: number, tolerance = 1e-7): void {
    assert.ok(Math.abs(value - expected) <= tolerance, `${value} au lieu de ${expected} ± ${tolerance}`);
}

function at(p: Position, target: Position): void {
    near(p.lat, target.lat);
    near(p.lon, target.lon);
}

near(solve('distance', [south, origin, east]).length, 2 * degree);
near(solve('bearing', [east, origin]).azimuth, 270);
near(solve('bearing', [origin, north]).azimuth, 0);
at(solve('projection', [origin], [degree], [90]).solutions[0], east);
at(solve('projection', [origin], [degree], [360]).solutions[0], north);
at(solve('midpoint', [west, east]).solutions[0], origin);
assert.deepEqual(solve('circle', [south], [161]).solutions, []);

const seam = [{ lat: 0, lon: 179 }, { lat: 0, lon: -179 }];
near(solve('distance', seam).length, 2 * degree);
near(Math.abs(solve('midpoint', seam).solutions[0].lon), 180);
at(solve('projection', [seam[0]], [2 * degree], [90]).solutions[0], seam[1]);

// Triangle sphérique rectangle à deux côtés de 1° : formule de l'excès par les demi-côtés.
const area = 2 * 6371008.8 ** 2 * Math.atan(Math.tan(Math.PI / 360) ** 2);
const diagonal = 6371008.8 * Math.acos(Math.cos(Math.PI / 180) ** 2);
near(solve('area', [origin, east, north]).area, area, 0.001);
near(solve('area', [north, east, origin]).area, area, 0.001);
near(solve('area', [origin, east, north]).length, 2 * degree + diagonal, 0.0001);
near(solve('area', [seam[0], { lat: 0, lon: 180 }, { lat: 1, lon: 179 }]).area, area, 0.001);
assert.throws(() => solve('area', [origin, east, north, { lat: 1, lon: 1 }]), /croise/);
assert.throws(() => solve('area', [west, origin, east]), /nulle/);

const pair = solve('circles', [west, east], [diagonal, diagonal]).solutions;
assert.equal(pair.length, 2);
pair.sort((a, b) => a.lat - b.lat);
at(pair[0], south);
at(pair[1], north);
const tangent = solve('circles', [west, east], [degree, degree]).solutions;
assert.equal(tangent.length, 1);
at(tangent[0], origin);
at(solve('circles', [origin, east], [3 * degree, 2 * degree]).solutions[0], { lat: 0, lon: 3 });
at(solve('circles', [origin, east], [2 * degree, 3 * degree]).solutions[0], { lat: 0, lon: -2 });
assert.throws(() => solve('circles', [origin, east], [20, 30]), /coupent pas/);
assert.throws(() => solve('circles', [origin, east], [2 * degree, 100]), /coupent pas/);

at(solve('rays', [west, south], [], [90, 0]).solutions[0], origin);
assert.throws(() => solve('rays', [west, south], [], [270, 0]), /avant/);
assert.throws(() => solve('rays', [west, east], [], [90, 270]), /alignés/);
const refs = [west, south, east];
const bearings = solve('triangulation', refs, [], [90, 0, 270]);
at(bearings.solutions[0], origin);
near(bearings.maxError, 0);
const distances = solve('trilateration', refs, [degree, degree, degree]);
at(distances.solutions[0], origin);
near(distances.maxError, 0);
const uncertain = solve('trilateration', refs, [degree + 2, degree, degree + 2]);
near(uncertain.maxError, 2, 0.001);
assert.throws(() => solve('trilateration', refs, [degree + 20, degree, degree + 20]), /écart/);
assert.throws(() => solve('triangulation', refs, [], [90, 0, 271]), /écart/);
assert.throws(() => solve('trilateration', [west, origin, east], [degree, degree, degree]), /alignés/);
assert.throws(() => solve('bearing', [origin, origin]));
assert.throws(() => solve('projection', [origin], [0], [0]));
assert.throws(() => solve('projection', [origin], [50], [361]));
assert.throws(() => solve('circle', [origin], [Infinity]));
assert.throws(() => solve('midpoint', [east, { lat: NaN, lon: 0 }]));
assert.throws(() => solve('area', [origin, east]));
console.log('map-geometry tests: all passed');
