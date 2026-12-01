/**
 * Item de la liste des alphabets et helpers de capacités/badges.
 */
import * as React from '@theia/core/shared/react';
import { Alphabet } from '../../common/alphabet-protocol';
import { AlphabetsService } from '../services/alphabets-service';
import { AlphabetPreview } from './list-alphabet-preview';
import { AlphabetPreviewMode } from './list-types';

export const alphabetHasLetters = (alphabet: Alphabet): boolean => {
    const letters = alphabet.alphabetConfig.characters?.letters;
    return letters === 'all' || (Array.isArray(letters) && letters.length > 0);
};

export const alphabetHasNumbers = (alphabet: Alphabet): boolean => {
    const numbers = alphabet.alphabetConfig.characters?.numbers;
    return numbers === 'all' || (Array.isArray(numbers) && numbers.length > 0);
};

export const alphabetHasSpecialCharacters = (alphabet: Alphabet): boolean => {
    const special = alphabet.alphabetConfig.characters?.special;
    return Boolean(special && Object.keys(special).length > 0);
};

export const computeAlphabetBadges = (alphabet: Alphabet, isCistercianTool: boolean): string[] => {
    const badges: string[] = [];
    if (isCistercianTool) {
        badges.push('outil');
    } else {
        badges.push(alphabet.alphabetConfig.type === 'font' ? 'font' : 'images');
    }
    if (alphabetHasLetters(alphabet)) {
        badges.push('A-Z');
    }
    if (alphabetHasNumbers(alphabet)) {
        badges.push('0-9');
    }
    if (alphabetHasSpecialCharacters(alphabet)) {
        badges.push('special');
    }
    return badges;
};

export interface AlphabetListItemProps {
    alphabet: Alphabet;
    isCistercianTool: boolean;
    isCompact: boolean;
    isFavorite: boolean;
    badges: string[];
    previewText: string;
    previewMode: AlphabetPreviewMode;
    fontSize: number;
    searchQuery: string;
    alphabetsService: AlphabetsService;
    onOpen: (alphabet: Alphabet) => void;
    onToggleFavorite: (alphabetId: string) => void;
}

/**
 * Item de liste isolé avec état de survol local. Le survol ne re-rend que cet
 * item (apparition de la preview), sans re-render du widget entier.
 */
export const AlphabetListItem: React.FC<AlphabetListItemProps> = React.memo(({
    alphabet,
    isCistercianTool,
    isCompact,
    isFavorite,
    badges,
    previewText,
    previewMode,
    fontSize,
    searchQuery,
    alphabetsService,
    onOpen,
    onToggleFavorite
}) => {
    const [hovered, setHovered] = React.useState(false);

    // Les correspondances nom/description répètent des champs déjà visibles :
    // seules les puces qui apportent une information complémentaire restent
    // affichées (tag, synonyme, README).
    const visibleSearchMatches = (alphabet.search_matches ?? []).filter(match =>
        !match.startsWith('nom:') && !match.startsWith('description:')
    );
    const hasSearchMatches = Boolean(searchQuery && visibleSearchMatches.length > 0);
    const shouldShowPreview = Boolean(
        previewText &&
        !isCistercianTool &&
        !isCompact &&
        (previewMode === 'always' || hovered)
    );
    const favoriteLabel = isFavorite ? 'Retirer des favoris' : 'Ajouter aux favoris';
    const openLabel = alphabet.description ? `${alphabet.name} — ${alphabet.description}` : alphabet.name;

    return (
        <div
            className={`alpha-list-item${isCompact ? ' alpha-list-item--compact' : ''}`}
            role='listitem'
            onClick={() => onOpen(alphabet)}
            onMouseEnter={() => setHovered(true)}
            onMouseLeave={() => setHovered(false)}
        >
            <div className='alpha-list-item__header'>
                {isCistercianTool && <i className='fa fa-calculator alpha-list-item__tool-icon' aria-hidden='true' />}
                <button
                    type='button'
                    onClick={event => {
                        event.stopPropagation();
                        onToggleFavorite(alphabet.id);
                    }}
                    title={favoriteLabel}
                    aria-label={favoriteLabel}
                    className={`alpha-btn alpha-btn--ghost alpha-list-item__favorite${isFavorite ? ' alpha-list-item__favorite--active' : ''}`}
                >
                    <i className={isFavorite ? 'fa fa-star' : 'fa fa-star-o'} aria-hidden='true' />
                </button>
                <button
                    type='button'
                    onClick={event => {
                        // Le nom est le vrai contrôle clavier de l'item (Enter/Espace
                        // natifs). On stoppe la propagation pour éviter un double
                        // déclenchement via la zone de clic non interactive du conteneur.
                        event.stopPropagation();
                        onOpen(alphabet);
                    }}
                    title={openLabel}
                    aria-label={openLabel}
                    className='alpha-btn alpha-btn--ghost alpha-list-item__name'
                >
                    {alphabet.name}
                </button>
                <span className='alpha-list-item__badges'>
                    {badges.map(badge => (
                        <span
                            key={`${alphabet.id}-badge-${badge}`}
                            className='alpha-list-item__badge'
                        >
                            {badge}
                        </span>
                    ))}
                </span>
            </div>
            {!isCompact && (
                <div className='alpha-list-item__description'>
                    {alphabet.description}
                </div>
            )}
            {hasSearchMatches && (
                <div className='alpha-list-item__matches'>
                    <div className='alpha-list-item__matches-title'>
                        Correspondances trouvées :
                    </div>
                    <div className='alpha-list-item__matches-list'>
                        {visibleSearchMatches.map(match => (
                            <span
                                key={`${alphabet.id}-match-${match}`}
                                className='alpha-list-item__match-chip'
                            >
                                {match}
                            </span>
                        ))}
                    </div>
                </div>
            )}
            {!isCompact && alphabet.tags && alphabet.tags.length > 0 && (
                <div className='alpha-list-item__tags'>
                    {alphabet.tags.slice(0, 3).map(tag => (
                        <span
                            key={tag}
                            className='alpha-list-item__tag'
                        >
                            {tag}
                        </span>
                    ))}
                </div>
            )}
            {shouldShowPreview && (
                <AlphabetPreview
                    alphabet={alphabet}
                    previewText={previewText}
                    fontSize={fontSize}
                    alphabetsService={alphabetsService}
                />
            )}
        </div>
    );
});
