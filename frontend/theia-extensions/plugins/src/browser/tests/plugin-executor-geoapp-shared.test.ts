import * as assert from 'assert/strict';
import {
    buildPluginExecutorGeoAppOpenChatDetail,
    dispatchPluginExecutorGeoAppOpenChatRequest,
    resolvePluginExecutorGeoAppWorkflowKind,
} from '../plugin-executor-geoapp-shared';
import { ListingClassificationResponse, ResolutionWorkflowResponse } from '../../common/plugin-protocol';

function classificationWith(partial: Partial<ListingClassificationResponse>): ListingClassificationResponse {
    return {
        source: 'direct_input',
        max_secret_fragments: 0,
        labels: [],
        recommended_actions: [],
        candidate_secret_fragments: [],
        hidden_signals: [],
        ...partial,
    } as ListingClassificationResponse;
}

function workflowWithKind(kind: string): ResolutionWorkflowResponse {
    return {
        workflow: { kind, confidence: 1, score: 1, reason: 'test', supporting_labels: [] },
    } as unknown as ResolutionWorkflowResponse;
}

function testSessionTitleFromGcCode(): void {
    const detail = buildPluginExecutorGeoAppOpenChatDetail('prompt', undefined, undefined, undefined, {
        geocacheId: 42,
        gcCode: 'gc123ab',
        name: 'Cache test',
    });
    assert.equal(detail.sessionTitle, 'CHAT IA - GC123AB');
    assert.equal(detail.geocacheId, 42);
    assert.equal(detail.gcCode, 'gc123ab');
    assert.equal(detail.geocacheName, 'Cache test');
}

function testSessionTitleFallbacks(): void {
    const fromName = buildPluginExecutorGeoAppOpenChatDetail('prompt', undefined, undefined, undefined, {
        name: 'La cache du bois',
    });
    assert.equal(fromName.sessionTitle, 'CHAT IA - La cache du bois');

    const fallback = buildPluginExecutorGeoAppOpenChatDetail('prompt');
    assert.equal(fallback.sessionTitle, 'CHAT IA - GeoApp');
    assert.equal(fallback.gcCode, undefined);
}

function testPromptUnchangedWithoutResumeState(): void {
    const detail = buildPluginExecutorGeoAppOpenChatDetail('Décodage demandé');
    assert.equal(detail.prompt, 'Décodage demandé');

    const emptyState = buildPluginExecutorGeoAppOpenChatDetail('Décodage demandé', undefined, undefined, {});
    assert.equal(emptyState.prompt, 'Décodage demandé');
}

function testResumeStateAppendedToPrompt(): void {
    const detail = buildPluginExecutorGeoAppOpenChatDetail('Décodage demandé', 'secret_code', 'solver', {
        step: 'decode',
        attempt: 3,
    });
    assert.ok(detail.prompt!.includes('Décodage demandé'));
    assert.ok(detail.prompt!.includes('RESUME_STATE_JSON'));
    assert.ok(detail.prompt!.includes('"step": "decode"'));
    assert.ok(detail.prompt!.includes('resume_state'));
    assert.equal(detail.workflowKind, 'secret_code');
    assert.equal(detail.preferredProfile, 'solver');
    assert.deepEqual(detail.resumeState, { step: 'decode', attempt: 3 });
}

function testDetailConstants(): void {
    const detail = buildPluginExecutorGeoAppOpenChatDetail('prompt');
    assert.equal(detail.focus, true);
    assert.equal(detail.sessionKind, 'auto');
}

function testDispatchUsesGeoAppOpenChatEvent(): void {
    let capturedName: string | undefined;
    let capturedDetail: unknown;
    const fakeWindow = {
        dispatchEvent: (event: { type: string; detail: unknown }) => {
            capturedName = event.type;
            capturedDetail = event.detail;
            return true;
        },
    };
    class FakeCustomEvent {
        constructor(public type: string, public init: { detail: unknown }) {}
        get detail(): unknown {
            return this.init.detail;
        }
    }

    const detail = buildPluginExecutorGeoAppOpenChatDetail('prompt');
    dispatchPluginExecutorGeoAppOpenChatRequest(
        fakeWindow as unknown as Window,
        FakeCustomEvent as unknown as typeof CustomEvent,
        detail
    );

    assert.equal(capturedName, 'geoapp-open-chat');
    assert.equal((capturedDetail as { prompt?: string }).prompt, 'prompt');
}

function testWorkflowResolutionWins(): void {
    const kind = resolvePluginExecutorGeoAppWorkflowKind(
        workflowWithKind('coord_transform'),
        classificationWith({ labels: [{ name: 'checker', confidence: 1, evidence: [] }] })
    );
    assert.equal(kind, 'coord_transform');
}

function testLabelFallbacks(): void {
    const cases: Array<[string, string]> = [
        ['checker', 'checker'],
        ['formula', 'formula'],
        ['hidden_content', 'hidden_content'],
        ['image_puzzle', 'image_puzzle'],
    ];
    for (const [label, expected] of cases) {
        const kind = resolvePluginExecutorGeoAppWorkflowKind(
            null,
            classificationWith({ labels: [{ name: label, confidence: 1, evidence: [] }] })
        );
        assert.equal(kind, expected, `label ${label}`);
    }
}

function testLabelPriorityOrder(): void {
    const kind = resolvePluginExecutorGeoAppWorkflowKind(
        null,
        classificationWith({
            labels: [
                { name: 'image_puzzle', confidence: 1, evidence: [] },
                { name: 'formula', confidence: 1, evidence: [] },
            ],
        })
    );
    assert.equal(kind, 'formula');
}

function testSecretFragmentsFallback(): void {
    const kind = resolvePluginExecutorGeoAppWorkflowKind(
        null,
        classificationWith({
            candidate_secret_fragments: [{ text: 'ABC' }],
        } as Partial<ListingClassificationResponse>)
    );
    assert.equal(kind, 'secret_code');
}

function testGeneralFallback(): void {
    assert.equal(resolvePluginExecutorGeoAppWorkflowKind(null, null), 'general');
    assert.equal(resolvePluginExecutorGeoAppWorkflowKind(undefined, classificationWith({})), 'general');
}

function main(): void {
    testSessionTitleFromGcCode();
    testSessionTitleFallbacks();
    testPromptUnchangedWithoutResumeState();
    testResumeStateAppendedToPrompt();
    testDetailConstants();
    testDispatchUsesGeoAppOpenChatEvent();
    testWorkflowResolutionWins();
    testLabelFallbacks();
    testLabelPriorityOrder();
    testSecretFragmentsFallback();
    testGeneralFallback();
    console.log('plugin-executor-geoapp-shared tests passed');
}

main();
