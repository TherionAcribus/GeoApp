const { test } = require('node:test');
const assert = require('node:assert');
const { readPosition, positionsFor, formatPosition } = require('../lib/browser/coordinate-display');

test('formatPosition Paris', () => {
    const p = { lat: 48.8567, lon: 2.3508 };
    assert.equal(formatPosition(p, 'dmm'), 'N 48° 51.402 E 002° 21.048');
    assert.equal(formatPosition(p, 'dms'), 'N 48° 51′ 24.12″ E 002° 21′ 02.88″');
    assert.equal(formatPosition(p, 'dd'), '48.856700, 2.350800');
});

test('negative S/W and zero', () => {
    const p = { lat: -33.8688, lon: -70.6693 };
    assert.equal(formatPosition(p, 'dmm'), 'S 33° 52.128 W 070° 40.158');
    const z = { lat: 0, lon: 0 };
    assert.equal(formatPosition(z, 'dd'), '0.000000, 0.000000');
    assert.equal(formatPosition(z, 'dmm'), 'N 00° 00.000 E 000° 00.000');
});

test('rollover kept under 60', () => {
    const p = { lat: 12.999999999, lon: -179.999999999 };
    const out = formatPosition(p, 'dmm');
    assert.ok(!/ 60\./.test(out), out);
    assert.match(out, /W 180° 00\.000/);
});

test('readPosition numeric pair first', () => {
    assert.deepEqual(readPosition(0, 0), { lat: 0, lon: 0 });
    assert.deepEqual(readPosition(48.5, 2.3, 'garbage'), { lat: 48.5, lon: 2.3 });
    assert.equal(readPosition(91, 0), undefined);
    assert.equal(readPosition(NaN, 10), undefined);
});

test('readPosition raw parsing', () => {
    const near = readPosition(undefined, undefined, 'N 48° 51,402 E 002° 21,048');
    assert.ok(Math.abs(near.lat - 48.8567) < 1e-9 && Math.abs(near.lon - 2.3508) < 1e-9);
    assert.equal(readPosition(undefined, undefined, 'N 48° 60.000 E 002° 21.048'), undefined);
    assert.equal(readPosition(undefined, undefined, 'n 48° 51.402 w 003° 00.000').lon < 0, true);
    assert.deepEqual(readPosition(undefined, undefined, '48.5, 2.3'), { lat: 48.5, lon: 2.3 });
    assert.deepEqual(readPosition(undefined, undefined, '-33.8688, -70.6693'), { lat: -33.8688, lon: -70.6693 });
    assert.equal(readPosition(undefined, undefined, 'S 46° 30.000 O 001° 30.000').lon, -1.5);
});

test('positionsFor never shows original as corrected', () => {
    const d = { id: 1, name: 'x', is_corrected: true, original_latitude: 48, original_longitude: 2 };
    const { corrected, published } = positionsFor(d);
    assert.equal(corrected, undefined);
    assert.deepEqual(published, { lat: 48, lon: 2 });
    const d2 = { id: 1, name: 'x', is_corrected: true, latitude: 48.9, longitude: 2.1, original_latitude: 48, original_longitude: 2 };
    const r = positionsFor(d2);
    assert.deepEqual(r.corrected, { lat: 48.9, lon: 2.1 });
    assert.deepEqual(r.published, { lat: 48, lon: 2 });
    const d3 = { id: 1, name: 'x', latitude: 48.9, longitude: 2.1, original_latitude: 48, original_longitude: 2 };
    assert.deepEqual(positionsFor(d3), { corrected: undefined, published: { lat: 48.9, lon: 2.1 } });
});
