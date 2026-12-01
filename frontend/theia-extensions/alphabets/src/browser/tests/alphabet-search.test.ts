import * as assert from 'assert/strict';
import {
    expandSearchTerms,
    normalizeSearchText,
    scoreTextField,
    searchAlphabetsRanked
} from '../alphabet-search';
import { Alphabet } from '../../common/alphabet-protocol';

function createAlphabet(overrides: Partial<Alphabet>): Alphabet {
    return {
        id: 'test-alphabet',
        name: 'Test alphabet',
        description: '',
        type: 'font',
        tags: [],
        alphabetConfig: {
            type: 'font',
            hasUpperCase: true,
            characters: {
                letters: 'all',
                numbers: []
            }
        },
        ...overrides
    };
}

function testNormalizeSearchText(): void {
    assert.equal(
        normalizeSearchText('  Crème   brûlée\nÉTÉ  '),
        'creme brulee ete',
        'accents, casse et espaces doivent être normalisés'
    );
}

function testExpandSearchTermsFiltersNoiseAndAddsSynonyms(): void {
    const terms = expandSearchTerms('the ab morse');

    assert.equal(terms[0], 'the ab morse', 'la requête complète normalisée reste le terme principal');
    assert.ok(terms.includes('morse'), 'le mot significatif doit être conservé');
    assert.ok(terms.includes('telegraphe'), 'les synonymes du mot significatif doivent être ajoutés');
    assert.ok(!terms.slice(1).includes('the'), 'les stop words ne doivent pas devenir des termes individuels');
    assert.ok(!terms.slice(1).includes('ab'), 'les mots de moins de 3 caractères doivent être ignorés');
}

function testScoreTextFieldWeightsPrimaryAndRelatedTerms(): void {
    const terms = expandSearchTerms('morse');

    assert.equal(scoreTextField('Morse international', terms, 14, 4), 14);
    assert.equal(scoreTextField('Radio amateur', terms, 14, 4), 4);
    assert.equal(scoreTextField('Braille', terms, 14, 4), 0);
}

function testRankingAccentsSynonymsAndImmutability(): void {
    const morse = createAlphabet({
        id: 'morse-code',
        name: 'Morse international',
        description: 'Communication codée',
        tags: []
    });
    const telegraphTagged = createAlphabet({
        id: 'chappe',
        name: 'Chappe',
        description: '',
        tags: ['Télégraphe']
    });
    const alphabets = [telegraphTagged, morse];

    const results = searchAlphabetsRanked('morse', alphabets);

    assert.equal(results.length, 2, 'le nom exact et le tag synonyme doivent ressortir');
    assert.equal(results[0].id, 'morse-code', 'une correspondance exacte dans le nom doit devancer un synonyme de tag');
    assert.ok((results[0].search_score ?? 0) > (results[1].search_score ?? 0));
    assert.equal(morse.search_score, undefined, 'la recherche locale ne doit pas muter la liste source');
    assert.ok(results[1].search_matches?.some(match => match.startsWith('synonyme:')), 'les synonymes doivent être expliqués');

    const accentResults = searchAlphabetsRanked('TÉLÉGRAPHE', alphabets);
    assert.equal(accentResults[0]?.id, 'chappe', 'la recherche doit être insensible aux accents et à la casse');
}

function testDisabledFieldsAndStopWordsOnlyQuery(): void {
    const morse = createAlphabet({
        id: 'morse-code',
        name: 'Morse international',
        tags: ['communication']
    });

    assert.equal(
        searchAlphabetsRanked('morse', [morse], { searchInName: false, searchInTags: false }).length,
        0,
        'sans champ actif, la recherche ne doit rien renvoyer'
    );

    const shortWords = createAlphabet({
        id: 'de',
        name: 'De',
        description: ''
    });
    assert.equal(
        searchAlphabetsRanked('de le', [shortWords]).length,
        0,
        'les mots vides ne doivent pas créer de correspondances parasites'
    );
}

function testOptionalReadmeScoring(): void {
    const alphabet = createAlphabet({
        id: 'readme-only',
        name: 'Sans rapport',
        description: '',
        tags: []
    });

    const results = searchAlphabetsRanked('secret', [alphabet], {
        searchInName: false,
        searchInTags: false,
        searchInReadme: true,
        getReadmeContent: () => 'Documentation avec un mot secret.'
    });

    assert.equal(results.length, 1);
    assert.ok(results[0].search_matches?.includes('description longue (README)'));
}

function run(): void {
    testNormalizeSearchText();
    testExpandSearchTermsFiltersNoiseAndAddsSynonyms();
    testScoreTextFieldWeightsPrimaryAndRelatedTerms();
    testRankingAccentsSynonymsAndImmutability();
    testDisabledFieldsAndStopWordsOnlyQuery();
    testOptionalReadmeScoring();
    // eslint-disable-next-line no-console
    console.log('alphabet-search tests passed');
}

run();
