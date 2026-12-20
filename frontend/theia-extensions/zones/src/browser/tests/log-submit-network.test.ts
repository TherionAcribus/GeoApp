/**
 * Classification des réponses du backend à l'envoi d'un log (log-submit-network).
 *
 * Le contrat qui compte : `NETWORK_FAILED_BEFORE_RESPONSE` est un échec FERME —
 * le backend n'a pas pu établir de connexion vers Geocaching.com, rien n'est
 * parti, le renvoi est sans risque. Le confondre avec les résultats ambigus
 * (`UNKNOWN_REMOTE_OUTCOME`, `OPERATION_IN_FLIGHT`) bloquerait des caches pour
 * rien ; inversement, traiter un ambigu comme un échec ferme créerait des doublons.
 */
import * as assert from 'assert/strict';
import { submitOneLog, LogSubmissionPayload, SubmitLogResult } from '../log-editor/log-submit-network';

// Le module utilise les globaux du navigateur : minuteurs et fetch.
(global as any).window = { setTimeout, clearTimeout };

function payload(): LogSubmissionPayload {
    return { text: 'TFTC', date: '2026-07-26', logType: 'note', favorite: false, operationId: 'op-test' };
}

function jsonResponse(status: number, body: unknown): Response {
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

async function submitWith(responder: (init: any) => Promise<Response>): Promise<SubmitLogResult> {
    const original = (global as any).fetch;
    (global as any).fetch = (_url: string, init: any) => responder(init);
    try {
        return await submitOneLog('http://backend', 42, payload());
    } finally {
        (global as any).fetch = original;
    }
}

async function testNetworkFailedBeforeResponseIsAFirmFailure(): Promise<void> {
    const result = await submitWith(async () => jsonResponse(502, {
        error: 'Log submission interrupted by a network error',
        error_code: 'NETWORK_FAILED_BEFORE_RESPONSE',
    }));
    assert.equal(result.ok, false);
    // Ni ambigu ni incertain : rien n'a quitté le serveur, le renvoi est sans risque.
    assert.ok(!result.ambiguous);
    assert.match(result.error || '', /injoignable/);
}

async function testSubmitFailedReconciledAbsentIsAFirmFailure(): Promise<void> {
    const result = await submitWith(async () => jsonResponse(502, {
        error: 'Geocaching.com response not recognized, and no matching log in the logbook',
        error_code: 'GC_SUBMIT_FAILED',
        reconciled: 'absent',
    }));
    assert.equal(result.ok, false);
    // Échec ferme malgré la réponse incomprise : la relecture du logbook prouve
    // que rien n'a été créé — jamais ambigu, le renvoi est sans risque.
    assert.ok(!result.ambiguous);
    assert.match(result.error || '', /rien n'a été créé/);
}

async function testUnknownRemoteOutcomeIsAmbiguous(): Promise<void> {
    const result = await submitWith(async () => jsonResponse(502, {
        error: 'Log submission interrupted by a network error',
        error_code: 'UNKNOWN_REMOTE_OUTCOME',
    }));
    assert.equal(result.ok, false);
    assert.equal(result.ambiguous, true);
}

async function testOperationInFlightIsAmbiguous(): Promise<void> {
    const result = await submitWith(async () => jsonResponse(409, {
        error: 'A submission for this log is still in flight',
        error_code: 'OPERATION_IN_FLIGHT',
    }));
    assert.equal(result.ok, false);
    assert.equal(result.ambiguous, true);
}

async function testUnrecognizedResponseIsAmbiguous(): Promise<void> {
    // Forme de réponse changée ou 5xx côté site : le log a pu être créé.
    const result = await submitWith(async () => jsonResponse(502, {
        error: 'Geocaching.com response not recognized',
        error_code: 'GC_UNRECOGNIZED_RESPONSE',
    }));
    assert.equal(result.ok, false);
    assert.equal(result.ambiguous, true);
}

async function testMissingLogReferenceIsAFirmFailure(): Promise<void> {
    // Refus structuré du site : rien n'a été créé, le renvoi est sans risque.
    const result = await submitWith(async () => jsonResponse(502, {
        error: 'Geocaching.com did not return a logReferenceCode',
        error_code: 'GC_MISSING_LOG_REFERENCE',
    }));
    assert.equal(result.ok, false);
    assert.ok(!result.ambiguous);
}

async function testTheRefusalReasonReachesTheUser(): Promise<void> {
    // Le motif remonté par Geocaching.com est la seule information utile :
    // il doit apparaître tel quel, pas la mécanique interne du logReferenceCode.
    const result = await submitWith(async () => jsonResponse(502, {
        error: 'Geocaching.com did not return a logReferenceCode',
        error_code: 'GC_MISSING_LOG_REFERENCE',
        gc_error_message: 'Log text is too short',
    }));
    assert.equal(result.ok, false);
    assert.match(result.error || '', /Log text is too short/);
    assert.doesNotMatch(result.error || '', /logReferenceCode/);
}

async function testARefusalWithoutReasonStaysHonest(): Promise<void> {
    const result = await submitWith(async () => jsonResponse(502, {
        error: 'Geocaching.com did not return a logReferenceCode',
        error_code: 'GC_MISSING_LOG_REFERENCE',
    }));
    assert.match(result.error || '', /sans motif précisé/);
}

async function testNotAuthenticatedIsAFirmFailureWithTheFlag(): Promise<void> {
    // Session morte : rien n'est parti (ni ambigu ni retry), mais le lot doit s'arrêter —
    // c'est le drapeau notAuthenticated qui le dit à l'appelant.
    const result = await submitWith(async () => jsonResponse(401, {
        error: 'Not authenticated with Geocaching.com',
        error_code: 'NOT_AUTHENTICATED',
    }));
    assert.equal(result.ok, false);
    assert.equal(result.notAuthenticated, true);
    assert.ok(!result.ambiguous);
    assert.match(result.error || '', /reconnectez-vous/);
}

async function testSuccessReturnsTheReferenceCode(): Promise<void> {
    const result = await submitWith(async () => jsonResponse(200, { log_reference_code: 'GL123ABC' }));
    assert.equal(result.ok, true);
    assert.equal(result.logReferenceCode, 'GL123ABC');
}

async function testAlreadyLoggedIsNotAmbiguous(): Promise<void> {
    const result = await submitWith(async () => jsonResponse(409, {
        error: 'Geocache already logged',
        error_code: 'ALREADY_LOGGED',
        found_date: '2026-07-20',
    }));
    assert.equal(result.ok, false);
    assert.equal(result.alreadyLogged, true);
    assert.equal(result.foundDate, '2026-07-20');
    assert.ok(!result.ambiguous);
}

async function testRetryAfterNetworkErrorReusesTheOperationId(): Promise<void> {
    // Premier essai : connexion coupée côté client (TypeError). Second : succès.
    // Le contrat anti-doublon repose sur le MÊME operationId aux deux essais.
    const bodies: any[] = [];
    let call = 0;
    const result = await submitWith(async (init: any) => {
        bodies.push(JSON.parse(init.body));
        call += 1;
        if (call === 1) {
            throw new TypeError('fetch failed');
        }
        return jsonResponse(200, { log_reference_code: 'GL999' });
    });
    assert.equal(result.ok, true);
    assert.equal(bodies.length, 2);
    assert.equal(bodies[0].operationId, 'op-test');
    assert.equal(bodies[1].operationId, 'op-test');
}

async function testTwoNetworkFailuresAreAmbiguous(): Promise<void> {
    const result = await submitWith(async () => {
        throw new TypeError('fetch failed');
    });
    assert.equal(result.ok, false);
    assert.equal(result.ambiguous, true);
}

async function testTextTooLongIsAFirmActionableFailure(): Promise<void> {
    // Validation du backend avant tout envoi : échec ferme, rien n'est parti,
    // le message doit être en français et dire qu'on peut corriger puis renvoyer.
    const result = await submitWith(async () => jsonResponse(400, {
        error: 'Log text too long',
        error_code: 'TEXT_TOO_LONG',
    }));
    assert.equal(result.ok, false);
    assert.ok(!result.ambiguous);
    assert.match(result.error || '', /4000 caractères/);
    assert.match(result.error || '', /renvoyez/);
}

async function testInvalidLogTypeIsAFirmFailure(): Promise<void> {
    const result = await submitWith(async () => jsonResponse(400, {
        error: 'Unsupported log type',
        error_code: 'INVALID_LOG_TYPE',
    }));
    assert.equal(result.ok, false);
    assert.ok(!result.ambiguous);
    assert.match(result.error || '', /Type de log non pris en charge/);
}

async function run(): Promise<void> {
    await testNetworkFailedBeforeResponseIsAFirmFailure();
    await testUnknownRemoteOutcomeIsAmbiguous();
    await testSubmitFailedReconciledAbsentIsAFirmFailure();
    await testOperationInFlightIsAmbiguous();
    await testUnrecognizedResponseIsAmbiguous();
    await testMissingLogReferenceIsAFirmFailure();
    await testTheRefusalReasonReachesTheUser();
    await testARefusalWithoutReasonStaysHonest();
    await testNotAuthenticatedIsAFirmFailureWithTheFlag();
    await testSuccessReturnsTheReferenceCode();
    await testAlreadyLoggedIsNotAmbiguous();
    await testRetryAfterNetworkErrorReusesTheOperationId();
    await testTwoNetworkFailuresAreAmbiguous();
    await testTextTooLongIsAFirmActionableFailure();
    await testInvalidLogTypeIsAFirmFailure();
    console.log('log-submit-network tests passed');
}

run().catch(error => {
    console.error(error);
    process.exit(1);
});
