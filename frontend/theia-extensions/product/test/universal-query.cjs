const { test } = require('node:test');
const assert = require('node:assert');
const { parsePosition, normalizeQuery } = require('../lib/browser/universal-query');

const close = (a, b) => Math.abs(a - b) < 1e-6;

test('DD pairs', () => {
    let p = parsePosition('48.8566, 2.3522');
    assert.ok(p && close(p.latitude, 48.8566) && close(p.longitude, 2.3522));
    p = parsePosition('-33.2 151.1');
    assert.ok(p && close(p.latitude, -33.2) && close(p.longitude, 151.1));
    p = parsePosition('48,8566 ; 2,3522');
    assert.ok(p && close(p.latitude, 48.8566) && close(p.longitude, 2.3522));
    p = parsePosition('48,8566 2,3522');
    assert.ok(p && close(p.latitude, 48.8566) && close(p.longitude, 2.3522));
});

test('DMM pairs with hemispheres', () => {
    const p = parsePosition('N 48° 51.402 E 002° 21.048');
    assert.ok(p && close(p.latitude, 48 + 51.402 / 60) && close(p.longitude, 2 + 21.048 / 60));
    const sw = parsePosition("S 33° 51.402' O 151° 12.5");
    assert.ok(sw && close(sw.latitude, -(33 + 51.402 / 60)) && close(sw.longitude, -(151 + 12.5 / 60)));
    const w = parsePosition('N 48° 51,402 W 002° 21,048');
    assert.ok(w && w.latitude > 0 && w.longitude < 0);
    const lower = parsePosition('n 48 51.402 e 002 21.048');
    assert.ok(lower && close(lower.latitude, 48 + 51.402 / 60));
});

test('rejects invalid boundaries and partial input', () => {
    assert.equal(parsePosition('N 48° 60.0 E 002° 21.0'), undefined); // minutes >= 60
    assert.equal(parsePosition('91.0, 2.0'), undefined);   // lat > 90
    assert.equal(parsePosition('45.0, 181.0'), undefined); // lon > 180
    assert.equal(parsePosition('12 rue de la Paix'), undefined); // street
    assert.equal(parsePosition('48.8566'), undefined);     // partial
    assert.equal(parsePosition(''), undefined);
    // Degrees may reach 90/180, minutes must stay < 60
    const pole = parsePosition('N 90° 0.0 E 000° 0.0');
    assert.ok(pole && close(pole.latitude, 90));
});

test('normalizeQuery extracts GC codes', () => {
    assert.equal(normalizeQuery('GC123'), 'GC123');
    assert.equal(normalizeQuery('  gc1abc  '), 'GC1ABC');
    assert.equal(normalizeQuery('https://coord.info/GC9F8X'), 'GC9F8X');
    assert.equal(normalizeQuery('https://www.geocaching.com/geocache/GC123_le-pont'), 'GC123');
    assert.equal(normalizeQuery('voir GC2XYZ demain'), 'GC2XYZ');
    assert.equal(normalizeQuery('nantes centre'), 'nantes centre');
    assert.equal(normalizeQuery('48.8566, 2.3522'), '48.8566, 2.3522');
});
