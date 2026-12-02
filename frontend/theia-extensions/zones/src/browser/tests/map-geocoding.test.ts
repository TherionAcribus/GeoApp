/**
 * Chaîne de résolution des fournisseurs de géocodage.
 *
 * Ce qui se teste ici est la règle de bascule Photon/Geoapify : une clé absente
 * ou blanche ne doit jamais envoyer l'utilisateur vers un fournisseur qui
 * répondra « clé invalide », et le repli ne s'active que s'il est demandé.
 */
import * as assert from 'assert/strict';
import { hasGeoapifyKey, resolveProviderChain, GeocodingConfig } from '../map/map-geocoding';

function config(overrides: Partial<GeocodingConfig>): GeocodingConfig {
    return {
        provider: 'photon',
        geoapifyApiKey: '',
        autoFallback: false,
        lang: 'fr',
        ...overrides
    };
}

function testKeyDetection(): void {
    assert.equal(hasGeoapifyKey({ geoapifyApiKey: 'abc123' }), true);
    assert.equal(hasGeoapifyKey({ geoapifyApiKey: '' }), false);
    // Une clé réduite à des espaces ne compte pas.
    assert.equal(hasGeoapifyKey({ geoapifyApiKey: '   ' }), false);
}

function testPhotonAloneWithoutFallback(): void {
    assert.deepEqual(resolveProviderChain(config({})), ['photon']);
}

function testPhotonWithFallsBackToGeoapifyOnlyWithKey(): void {
    // Sans clé, le repli vers Geoapify ne sert à rien : il n'est pas proposé.
    assert.deepEqual(resolveProviderChain(config({ autoFallback: true })), ['photon']);
    assert.deepEqual(
        resolveProviderChain(config({ autoFallback: true, geoapifyApiKey: 'k' })),
        ['photon', 'geoapify']
    );
}

function testGeoapifyWithoutKeyFallsBackToPhoton(): void {
    // Demander Geoapify sans clé ne doit pas produire de requête vouée à l'échec.
    assert.deepEqual(
        resolveProviderChain(config({ provider: 'geoapify' })),
        ['photon']
    );
}

function testGeoapifyChainWithFallback(): void {
    assert.deepEqual(
        resolveProviderChain(config({ provider: 'geoapify', geoapifyApiKey: 'k' })),
        ['geoapify']
    );
    assert.deepEqual(
        resolveProviderChain(config({ provider: 'geoapify', geoapifyApiKey: 'k', autoFallback: true })),
        ['geoapify', 'photon']
    );
}

testKeyDetection();
testPhotonAloneWithoutFallback();
testPhotonWithFallsBackToGeoapifyOnlyWithKey();
testGeoapifyWithoutKeyFallsBackToPhoton();
testGeoapifyChainWithFallback();

console.log('map-geocoding.test.ts OK');
