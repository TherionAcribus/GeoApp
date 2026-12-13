const { test } = require('node:test');
const assert = require('node:assert');
const { ActivityStore } = require('../lib/browser/activity-store');

test('progress clamped, terminal idempotent', () => {
    const store = new ActivityStore();
    const h = store.start('T1');
    h.report(150);
    assert.equal(store.entries[0].progress, 100);
    h.report(-5);
    assert.equal(store.entries[0].progress, 0);
    h.report(NaN);
    assert.equal(store.entries[0].progress, undefined);
    h.finish('success', 'ok');
    assert.equal(store.entries[0].status, 'success');
    h.finish('error');            // ignoré : terminal
    h.report(50);                 // ignoré
    assert.equal(store.entries[0].status, 'success');
    assert.equal(store.entries[0].progress, 100);   // succès = 100 %
    assert.ok(store.entries[0].ended);
    assert.equal(store.entries[0].cancel, undefined);
});

test('cancel called once, stays running until backend finishes', () => {
    const store = new ActivityStore();
    let calls = 0;
    const h = store.start('T', 'ctx', () => { calls++; });
    const id = store.entries[0].id;
    store.requestCancel(id);
    assert.equal(calls, 1);
    assert.equal(store.entries[0].cancelling, true);
    store.requestCancel(id);
    assert.equal(calls, 1);
    h.finish('cancelled');
    assert.equal(store.entries[0].status, 'cancelled');
    store.requestCancel(id);
    assert.equal(calls, 1);
});

test('active first then finished, cap 30 finished, running never evicted', () => {
    const store = new ActivityStore();
    const keep = store.start('KEEP');
    for (let i = 0; i < 40; i++) {
        store.start(`F${i}`).finish('success');
    }
    const ids = store.entries.map(e => e.title);
    assert.equal(ids[0], 'KEEP');
    assert.equal(store.entries.length, 31);
    assert.equal(ids.filter(t => t === 'F0').length, 0);   // plus ancien évincé
    assert.ok(ids.includes('F39'));
});

test('clearFinished keeps running only; simultaneous tasks independent', () => {
    const store = new ActivityStore();
    const a = store.start('A');
    const b = store.start('B');
    a.report(10); b.report(20);
    a.finish('error', 'x');
    store.clearFinished();
    assert.deepEqual(store.entries.map(e => e.title), ['B']);
    assert.equal(store.entries[0].progress, 20);
});

test('onChange fires', () => {
    const store = new ActivityStore();
    let n = 0;
    store.onChange(() => n++);
    const h = store.start('A');
    h.report(1); h.finish('success');
    assert.ok(n >= 3);
});

test('31 concurrent finishing reverse order: latest finished first, listener never sees >30 finished', () => {
    const store = new ActivityStore();
    let maxFinished = 0;
    store.onChange(() => {
        maxFinished = Math.max(maxFinished, store.entries.filter(a => a.status !== 'running').length);
    });
    const handles = [];
    for (let i = 0; i < 31; i++) {
        handles.push(store.start(`T${i}`));
    }
    for (let i = handles.length - 1; i >= 0; i--) {
        handles[i].finish('success');
    }
    const finished = store.entries.filter(a => a.status !== 'running');
    assert.equal(finished.length, 30);
    assert.equal(finished[0].title, 'T0');          // dernière terminée en tête
    assert.equal(maxFinished, 30);                  // jamais > 30 observé
});
