import * as assert from 'assert/strict';
import { findNoteCoordinates, formatDdmCoordinate } from '../note-coordinates';

// Le backend n'accepte les waypoints qu'en DDM strict ou décimal
// (re.fullmatch dans _parse_waypoint_position) : le formatage canonique doit
// correspondre à ce motif, sinon le waypoint serait créé sans lat/lon.
const BACKEND_DDM_RE = /^([NS])\s*([0-9]{1,2})\s*°\s*([0-9]{1,2}(?:[.,][0-9]+)?)\s*['′]?\s*,?\s*([EWO])\s*([0-9]{1,3})\s*°\s*([0-9]{1,2}(?:[.,][0-9]+)?)\s*['′]?$/i;

function testFormatDdmMatchesBackendContract(): void {
    const formatted = formatDdmCoordinate(48 + 51.123 / 60, 2 + 20.456 / 60);
    assert.ok(BACKEND_DDM_RE.test(formatted), `« ${formatted} » doit être parseable par le backend`);
}

function testFormatDdmValues(): void {
    assert.equal(formatDdmCoordinate(48 + 51.123 / 60, 2 + 20.456 / 60), "N 48° 51.123' E 2° 20.456'");
    assert.equal(formatDdmCoordinate(-(33 + 52 / 60), -(118 + 24.5 / 60)), "S 33° 52.000' W 118° 24.500'");
}

function testFormatDdmMinuteCarry(): void {
    // 48° 59.99996' arrondit à 60.000' — doit reporter sur le degré.
    const formatted = formatDdmCoordinate(48 + 59.99996 / 60, 2.5);
    assert.equal(formatted, "N 49° 00.000' E 2° 30.000'");
}

function testRoundTrip(): void {
    // Détecter puis reformater conserve la position à moins d'un mètre
    // (0.001' de minute ≈ 1,8 m — la précision du format est celle du geocaching).
    const text = 'Final : N 48° 51\' 23" E 2° 20\' 15"';
    const found = findNoteCoordinates(text);
    assert.equal(found.length, 1);
    const formatted = formatDdmCoordinate(found[0].latitude, found[0].longitude);
    const reparsed = findNoteCoordinates(formatted);
    assert.equal(reparsed.length, 1, 'le format canonique est lui-même détectable');
    assert.ok(Math.abs(reparsed[0].latitude - found[0].latitude) < 1e-5);
    assert.ok(Math.abs(reparsed[0].longitude - found[0].longitude) < 1e-5);
}

function testClassicDdm(): void {
    const text = 'Le final est en N 48° 51.123 E 2° 20.456, bonne chance';
    const found = findNoteCoordinates(text);
    assert.equal(found.length, 1);
    assert.equal(found[0].raw, 'N 48° 51.123 E 2° 20.456');
    assert.ok(Math.abs(found[0].latitude - (48 + 51.123 / 60)) < 1e-6, `lat=${found[0].latitude}`);
    assert.ok(Math.abs(found[0].longitude - (2 + 20.456 / 60)) < 1e-6, `lon=${found[0].longitude}`);
    // Les bornes désignent exactement le texte source.
    assert.equal(text.slice(found[0].start, found[0].end), found[0].raw);
}

function testDdmVariants(): void {
    // Virgule décimale, deux-points, º, virgule de séparation.
    const found = findNoteCoordinates('Rendez-vous N:48º51,123, E 002° 20,456 !');
    assert.equal(found.length, 1);
    assert.ok(Math.abs(found[0].latitude - (48 + 51.123 / 60)) < 1e-6);
    assert.ok(Math.abs(found[0].longitude - (2 + 20.456 / 60)) < 1e-6);
}

function testNegativeDirections(): void {
    const found = findNoteCoordinates('Cache : S 33° 52.000 W 118° 24.500');
    assert.equal(found.length, 1);
    assert.ok(found[0].latitude < 0, 'S doit être négatif');
    assert.ok(found[0].longitude < 0, 'W doit être négatif');
}

function testDms(): void {
    const found = findNoteCoordinates('Coords N 48° 51\' 23" E 2° 20\' 15"');
    assert.equal(found.length, 1);
    assert.ok(Math.abs(found[0].latitude - (48 + 51 / 60 + 23 / 3600)) < 1e-6, `lat=${found[0].latitude}`);
    assert.ok(Math.abs(found[0].longitude - (2 + 20 / 60 + 15 / 3600)) < 1e-6);
}

function testMultipleCoordinates(): void {
    const found = findNoteCoordinates('Étape 1 : N 48° 51.000 E 2° 20.000 puis N 48° 52.000 E 2° 21.000');
    assert.equal(found.length, 2);
    assert.ok(found[0].start < found[1].start, 'triées par position');
}

function testInvalidValuesRejected(): void {
    // Minutes >= 60 : invalide.
    assert.equal(findNoteCoordinates('N 48° 75.123 E 2° 20.456').length, 0);
    // Degrés de latitude > 90 : invalide.
    assert.equal(findNoteCoordinates('N 95° 51.123 E 2° 20.456').length, 0);
    // Degrés de longitude > 180 : invalide.
    assert.equal(findNoteCoordinates('N 48° 51.123 E 200° 20.456').length, 0);
}

function testNoFalsePositivesOnCalculations(): void {
    // Des calculs de puzzle typiques ne doivent rien produire.
    assert.equal(findNoteCoordinates('A = 3 * 5 + 2, B = A - 7').length, 0);
    assert.equal(findNoteCoordinates('Compter 48 pas puis 20 mètres').length, 0);
    assert.equal(findNoteCoordinates('N = 48 et E = 2, additionner').length, 0);
}

function testDmsPreferredOverDdm(): void {
    // Une chaîne DMS ne doit pas être capturée partiellement par le motif DDM.
    const text = 'N 48° 51\' 23" E 2° 20\' 15"';
    const found = findNoteCoordinates(text);
    assert.equal(found.length, 1, 'une seule détection, pas de doublon DDM');
    assert.equal(found[0].raw, text);
}

function testNoCoordinates(): void {
    assert.equal(findNoteCoordinates('').length, 0);
    assert.equal(findNoteCoordinates('Simple note sans rien').length, 0);
}

const tests: Array<[string, () => void]> = [
    ['testFormatDdmMatchesBackendContract', testFormatDdmMatchesBackendContract],
    ['testFormatDdmValues', testFormatDdmValues],
    ['testFormatDdmMinuteCarry', testFormatDdmMinuteCarry],
    ['testRoundTrip', testRoundTrip],
    ['testClassicDdm', testClassicDdm],
    ['testDdmVariants', testDdmVariants],
    ['testNegativeDirections', testNegativeDirections],
    ['testDms', testDms],
    ['testMultipleCoordinates', testMultipleCoordinates],
    ['testInvalidValuesRejected', testInvalidValuesRejected],
    ['testNoFalsePositivesOnCalculations', testNoFalsePositivesOnCalculations],
    ['testDmsPreferredOverDdm', testDmsPreferredOverDdm],
    ['testNoCoordinates', testNoCoordinates],
];

let failures = 0;
for (const [name, fn] of tests) {
    try {
        fn();
        console.log(`  ok ${name}`);
    } catch (error) {
        failures++;
        console.error(`  FAIL ${name}: ${(error as Error).message}`);
    }
}

if (failures > 0) {
    console.error(`${failures} test(s) en échec`);
    process.exit(1);
}
console.log(`${tests.length} tests note-coordinates passent`);
