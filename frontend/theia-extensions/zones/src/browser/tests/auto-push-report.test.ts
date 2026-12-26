import * as assert from 'assert/strict';
import { describeAutoPushOutcome, describeRetryOutcomes } from '../auto-push-report';

function testNoAutoPushField(): void {
    assert.equal(describeAutoPushOutcome(undefined), undefined);
    assert.equal(describeAutoPushOutcome({}), undefined);
    assert.equal(describeAutoPushOutcome({ success: true }), undefined);
    assert.equal(describeAutoPushOutcome({ auto_push: { attempted: false } }), undefined);
}

function testSuccessOutcome(): void {
    const msg = describeAutoPushOutcome({ auto_push: { attempted: true, ok: true } });
    assert.equal(msg?.kind, 'info');
    assert.ok(msg?.text.includes('envoyées automatiquement'));
}

function testFailureMentionsRetry(): void {
    const msg = describeAutoPushOutcome({ auto_push: { attempted: true, ok: false, error: 'session expirée', will_retry: true } });
    assert.equal(msg?.kind, 'warn');
    assert.ok(msg?.text.includes('session expirée'), 'la raison est visible');
    assert.ok(msg?.text.includes('nouvelle tentative'), 'le retry est annoncé');
}

function testRetryOutcomesSuccess(): void {
    const messages = describeRetryOutcomes([{ gc_code: 'GC1', ok: true }]);
    assert.equal(messages.length, 1);
    assert.equal(messages[0].kind, 'info');
    assert.ok(messages[0].text.includes('GC1'));
}

function testRetryOutcomesDroppedIsSilent(): void {
    // Une demande abandonnée (coords réinitialisées) n'est ni un succès ni un échec.
    const messages = describeRetryOutcomes([{ gc_code: 'GC1', ok: true, dropped: true }]);
    assert.equal(messages.length, 0);
}

function testRetryOutcomesMixed(): void {
    const messages = describeRetryOutcomes([
        { gc_code: 'GC1', ok: true },
        { gc_code: 'GC2', ok: false, error: 'réseau' },
        { gc_code: 'GC3', ok: false, error: 'réseau' },
    ]);
    assert.equal(messages.length, 2);
    assert.equal(messages[0].kind, 'info');
    assert.equal(messages[1].kind, 'warn');
    assert.ok(messages[1].text.includes('2 envois'));
}

const tests: Array<[string, () => void]> = [
    ['testNoAutoPushField', testNoAutoPushField],
    ['testSuccessOutcome', testSuccessOutcome],
    ['testFailureMentionsRetry', testFailureMentionsRetry],
    ['testRetryOutcomesSuccess', testRetryOutcomesSuccess],
    ['testRetryOutcomesDroppedIsSilent', testRetryOutcomesDroppedIsSilent],
    ['testRetryOutcomesMixed', testRetryOutcomesMixed],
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
console.log(`${tests.length} tests auto-push-report passent`);
