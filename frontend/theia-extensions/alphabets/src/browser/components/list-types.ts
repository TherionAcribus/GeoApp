/**
 * Types partagés par les composants de la liste des alphabets.
 */

export type AlphabetFamilyFilter = 'all' | 'fiction' | 'runes' | 'communication' | 'numeric' | 'tactile' | 'visual';
export type AlphabetCapabilityFilter = 'all' | 'letters' | 'numbers' | 'special';
export type AlphabetScopeFilter = 'all' | 'favorites' | 'recent';
export type AlphabetViewMode = 'compact' | 'detailed';
export type AlphabetPreviewMode = 'hover' | 'always';

export interface AlphabetFamilyFilterOption {
    id: AlphabetFamilyFilter;
    label: string;
}

export interface AlphabetExampleOption {
    label: string;
    value: string;
}
