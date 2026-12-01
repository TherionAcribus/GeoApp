/**
 * Recherche locale d'alphabets.
 *
 * Ce module reprend la logique de ranking du backend pour les champs disponibles
 * dans les métadonnées déjà chargées côté client. Il est volontairement pur
 * (aucune requête réseau, aucune mutation des alphabets passés en entrée) afin
 * de pouvoir être testé unitairement et réutilisé hors du widget.
 */
import { Alphabet } from '../common/alphabet-protocol';

/**
 * Synonymes orientés géocaching, alignés sur la table du backend.
 * Les clés et valeurs sont normalisées à l'usage par `expandSearchTerms`.
 */
export const SEARCH_SYNONYMS: Record<string, string[]> = {
    alien: ['extraterrestre', 'fiction', 'sf', 'science fiction', 'aurebesh', 'kryptonian', 'borg', 'fremen', 'romulan'],
    ancien: ['antique', 'rune', 'runique', 'templier', 'theban', 'malachim', 'enochian', 'futhark'],
    aveugle: ['braille', 'tactile', 'relief', 'malvoyant'],
    binaire: ['binary', 'bits', 'zero un', 'informatique'],
    chiffre: ['nombre', 'numero', 'numeral', 'numeric', 'cistercien'],
    cochon: ['pigpen', 'pig pen', 'parc a cochons', 'franc macon', 'maconnique'],
    couleur: ['color', 'couleurs', 'resistor', 'resistance', 'ohm', 'hexahue'],
    drapeau: ['flag', 'flags', 'maritime', 'naval', 'semaphore', 'signal'],
    jeu: ['game', 'video game', 'jeu video', 'space invaders', 'pokemon', 'zelda', 'final fantasy'],
    marin: ['maritime', 'naval', 'drapeau', 'drapeaux', 'semaphore', 'signal'],
    morse: ['telegraphe', 'telegraph', 'signal', 'radio', 'sos'],
    musique: ['music', 'notes', 'partition'],
    rune: ['runique', 'runes', 'futhark', 'hobbit', 'ancien'],
    runique: ['rune', 'runes', 'futhark', 'hobbit', 'ancien'],
    signal: ['signaux', 'communication', 'morse', 'semaphore', 'drapeau', 'telegraphe'],
    symbole: ['symboles', 'glyphes', 'pictogramme', 'icone'],
    telegraphe: ['telegraph', 'morse', 'chappe', 'signal', 'communication']
};

const SEARCH_STOP_WORDS = new Set([
    'de', 'la', 'le', 'les', 'du', 'des', 'un', 'une', 'et', 'en', 'au', 'aux',
    'the', 'a', 'an', 'of', 'in', 'on', 'for', 'with', 'dans', 'sur', 'par', 'ou'
]);

export interface AlphabetSearchRankedOptions {
    searchInName?: boolean;
    searchInTags?: boolean;
    searchInReadme?: boolean;
    /**
     * La recherche locale n'a pas les README en mémoire : ce point d'extension
     * permet tout de même de tester/reutiliser le même algorithme avec un texte
     * fourni par l'appelant. Le widget conserve le chemin serveur pour ce cas.
     */
    getReadmeContent?: (alphabetId: string) => string;
}

/**
 * Normalise un texte pour une recherche insensible aux accents et à la casse.
 * Même contrat que le backend : NFD, suppression des marques non espacées,
 * minuscules, puis collapse des espaces.
 */
export function normalizeSearchText(value: unknown): string {
    return String(value ?? '')
        .normalize('NFD')
        .replace(/\p{Mn}/gu, '')
        .toLowerCase()
        .replace(/\s+/g, ' ')
        .trim();
}

/**
 * Étend une requête avec ses mots significatifs et leurs synonymes.
 *
 * L'index 0 reste toujours la requête normalisée complète : c'est elle qui
 * reçoit le score "exact". Les mots individuels trop courts (< 3) ou vides de
 * sens ne sont pas ajoutés, afin d'éviter qu'un « de » ou un « the » ne fasse
 * remonter presque toute la liste.
 */
export function expandSearchTerms(query: string): string[] {
    const normalizedQuery = normalizeSearchText(query);
    const terms = [normalizedQuery];
    const words = normalizedQuery
        .split(/[^a-z0-9]+/)
        .filter(word => word.length >= 3 && !SEARCH_STOP_WORDS.has(word));

    for (const word of words) {
        if (!terms.includes(word)) {
            terms.push(word);
        }
        for (const synonym of SEARCH_SYNONYMS[word] ?? []) {
            const normalizedSynonym = normalizeSearchText(synonym);
            if (normalizedSynonym && !terms.includes(normalizedSynonym)) {
                terms.push(normalizedSynonym);
            }
        }
    }

    return terms;
}

/**
 * Score un champ texte : le terme principal vaut `exactScore`, chaque terme
 * dérivé (mot significatif ou synonyme) vaut `relatedScore`.
 */
export function scoreTextField(fieldValue: unknown, terms: string[], exactScore: number, relatedScore: number): number {
    const haystack = normalizeSearchText(fieldValue);
    if (!haystack) {
        return 0;
    }

    let score = 0;
    terms.forEach((term, index) => {
        if (term && haystack.includes(term)) {
            score += index === 0 ? exactScore : relatedScore;
        }
    });
    return score;
}

function getSearchBlob(alphabet: Alphabet): string {
    const tags = Array.isArray(alphabet.tags) ? alphabet.tags : [];
    return [
        alphabet.id,
        alphabet.name,
        alphabet.description,
        alphabet.category ?? '',
        alphabet.type,
        alphabet.source ?? '',
        tags.join(' ')
    ].join(' ');
}

/**
 * Recherche enrichie avec les mêmes pondérations que le backend.
 *
 * Les objets retournés sont des copies superficielles : `search_score` et
 * `search_matches` ne polluent pas `allAlphabets`, ce qui évite qu'un ancien
 * score survive quand on repasse ensuite en tri alphabétique.
 */
export function searchAlphabetsRanked(
    query: string,
    alphabets: Alphabet[],
    options: AlphabetSearchRankedOptions = {}
): Alphabet[] {
    if (!query || query.trim() === '') {
        return [...alphabets];
    }

    const searchInName = options.searchInName !== false;
    const searchInTags = options.searchInTags !== false;
    const searchInReadme = options.searchInReadme === true;
    const queryTerms = expandSearchTerms(query);
    const primaryQuery = queryTerms[0];
    const results: Alphabet[] = [];

    for (const alphabet of alphabets) {
        let score = 0;
        const matches: string[] = [];

        if (searchInName) {
            const nameScore = scoreTextField(alphabet.name, queryTerms, 14, 4);
            if (nameScore > 0) {
                score += nameScore;
                matches.push(`nom: ${alphabet.name ?? ''}`);
            }

            const descriptionScore = scoreTextField(alphabet.description, queryTerms, 8, 2);
            if (descriptionScore > 0) {
                score += descriptionScore;
                matches.push(`description: ${alphabet.description ?? ''}`);
            }

            for (const value of [alphabet.id, alphabet.category ?? '', alphabet.type, alphabet.source ?? '']) {
                score += scoreTextField(value, queryTerms, 5, 1);
            }
        }

        const tags = Array.isArray(alphabet.tags) ? alphabet.tags : [];
        if (searchInTags) {
            for (const tag of tags) {
                const tagScore = scoreTextField(tag, queryTerms, 10, 3);
                if (tagScore > 0) {
                    score += tagScore;
                    matches.push(`tag: ${tag}`);
                }
            }
        }

        if (searchInReadme) {
            const readmeScore = scoreTextField(options.getReadmeContent?.(alphabet.id) ?? '', queryTerms, 4, 1);
            if (readmeScore > 0) {
                score += readmeScore;
                matches.push('description longue (README)');
            }
        }

        if (searchInName || searchInTags || searchInReadme) {
            for (const word of primaryQuery.split(' ')) {
                if (word.length >= 3) {
                    if (searchInName) {
                        if (normalizeSearchText(alphabet.name).includes(word)) {
                            score += 2;
                        }
                        if (normalizeSearchText(alphabet.description).includes(word)) {
                            score += 1;
                        }
                    }
                    if (searchInTags) {
                        for (const tag of tags) {
                            if (normalizeSearchText(tag).includes(word)) {
                                score += 1;
                            }
                        }
                    }
                }
            }
        }

        const searchBlob = getSearchBlob(alphabet);
        const matchedSynonyms = queryTerms.slice(1).filter(term =>
            term && scoreTextField(searchBlob, [term], 1, 1) > 0
        );
        if (matchedSynonyms.length > 0) {
            matches.push(`synonyme: ${matchedSynonyms.slice(0, 3).join(', ')}`);
        }

        if (score > 0) {
            results.push({
                ...alphabet,
                search_score: score,
                search_matches: Array.from(new Set(matches))
            });
        }
    }

    results.sort((a, b) => (b.search_score ?? 0) - (a.search_score ?? 0));
    return results;
}
