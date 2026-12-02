/**
 * Utilitaires de coordonnées de la carte.
 *
 * Ce qui se teste ici est le contrat qui sert de fondation au reste du module :
 * conversions lon/lat, étendues, format « N 48° 51.396 » affiché dans les menus
 * contextuels et distances de regroupement. Une erreur ici se propage partout.
 */
import * as assert from 'assert/strict';
import {
    lonLatToMapCoordinate,
    mapCoordinateToLonLat,
    calculateExtent,
    formatGeocachingCoordinates,
    calculateDistance
} from '../map/map-utils';

function testLonLatRoundTrip(): void {
    // Paris — la conversion Web Mercator doit être réversible.
    const coord = lonLatToMapCoordinate(2.3522, 48.8566);
    const [lon, lat] = mapCoordinateToLonLat(coord);
    assert.ok(Math.abs(lon - 2.3522) < 1e-6, `longitude: ${lon}`);
    assert.ok(Math.abs(lat - 48.8566) < 1e-6, `latitude: ${lat}`);
}

function testExtentOfSinglePoint(): void {
    // Un seul point ne s'effondre pas en étendue nulle (le fit n'aurait aucune marge).
    const extent = calculateExtent([[1000, 2000]]);
    assert.deepEqual(extent, [0, 1000, 2000, 3000]);
}

function testExtentOfMultiplePoints(): void {
    const extent = calculateExtent([[10, 20], [-5, 30], [15, -10]]);
    assert.deepEqual(extent, [-5, -10, 15, 30]);
}

function testExtentOfNothing(): void {
    assert.equal(calculateExtent([]), null);
}

function testFormatGeocachingCoordinates(): void {
    // Le format exact attendu par les copier-coller vers geocaching.com.
    assert.equal(
        formatGeocachingCoordinates(2.3522, 48.8566),
        'N 48° 51.396 E 002° 21.132'
    );
}

function testFormatGeocachingCoordinatesNegative(): void {
    // Hémisphères sud/ouest : directions S/W et minutes complétées d'un zéro.
    const formatted = formatGeocachingCoordinates(-0.1276, -51.5072);
    assert.ok(formatted.startsWith('S 51°'), formatted);
    assert.ok(formatted.includes('W 000°'), formatted);
}

function testFormatMinutesBelowTen(): void {
    // Les minutes sous 10 doivent être préfixées : « 5.396 » devient « 05.396 ».
    // lat = 0.089933° → 5.396 minutes
    const formatted = formatGeocachingCoordinates(0, 0.089933);
    assert.ok(formatted.includes('05.396'), formatted);
}

function testCalculateDistance(): void {
    // Paris → Lyon ≈ 392 km à vol d'oiseau.
    const distance = calculateDistance(2.3522, 48.8566, 4.8357, 45.7640);
    assert.ok(Math.abs(distance - 392) < 5, `distance: ${distance}`);
}

function testCalculateDistanceZero(): void {
    assert.equal(calculateDistance(2, 48, 2, 48), 0);
}

testLonLatRoundTrip();
testExtentOfSinglePoint();
testExtentOfMultiplePoints();
testExtentOfNothing();
testFormatGeocachingCoordinates();
testFormatGeocachingCoordinatesNegative();
testFormatMinutesBelowTen();
testCalculateDistance();
testCalculateDistanceZero();

console.log('map-utils.test.ts OK');
