/**
 * Prévisualisation d'un alphabet dans la liste (police ou images).
 */
import * as React from '@theia/core/shared/react';
import { Alphabet } from '../../common/alphabet-protocol';
import { AlphabetsService } from '../services/alphabets-service';
import {
    ensureAlphabetFontLoaded,
    getFontFamily,
    getImageResourcePathCandidates,
    resolveAlphabetImageSource
} from '../alphabet-symbol-resolver';

export const MAX_FONT_PREVIEW_LENGTH = 40;
const IMAGE_PREVIEW_LENGTH = 10;

export interface AlphabetPreviewProps {
    alphabet: Alphabet;
    previewText: string;
    fontSize: number;
    alphabetsService: AlphabetsService;
}

interface PreviewCharacterEntry {
    key: string;
    char: string;
    resourcePaths: string[];
}

/**
 * Rendu isolé de la prévisualisation : le chargement des images/polices reste
 * local à ce composant et ne concerne pas l'état global de la liste.
 */
export const AlphabetPreview: React.FC<AlphabetPreviewProps> = React.memo(
    ({ alphabet, previewText, fontSize, alphabetsService }) => {
        const { alphabetConfig } = alphabet;
        const fontFamily = React.useMemo(() => getFontFamily(alphabet.id), [alphabet.id]);
        const [resolvedPreviewSources, setResolvedPreviewSources] = React.useState<Record<string, string | null>>({});
        const characterArray = React.useMemo(() => {
            if (!previewText) {
                return [];
            }
            return Array.from(previewText);
        }, [previewText]);
        const previewEntries = React.useMemo<PreviewCharacterEntry[]>(() => {
            if (alphabetConfig.type !== 'images') {
                return [];
            }

            return characterArray.slice(0, IMAGE_PREVIEW_LENGTH).map((char, index) => ({
                key: `${alphabet.id}-${index}-${char}`,
                char,
                resourcePaths: getImageResourcePathCandidates(alphabetConfig, char)
            }));
        }, [alphabet.id, alphabetConfig, characterArray]);

        React.useEffect(() => {
            let cancelled = false;

            if (alphabetConfig.type !== 'images') {
                return () => {
                    cancelled = true;
                };
            }

            previewEntries.forEach(entry => {
                if (entry.resourcePaths.length === 0) {
                    return;
                }

                void resolveAlphabetImageSource(alphabet.id, alphabetConfig, entry.char, alphabetsService)
                    .then(resolvedSource => {
                        if (cancelled) {
                            return;
                        }

                        setResolvedPreviewSources(currentState => {
                            if (currentState[entry.key] === resolvedSource) {
                                return currentState;
                            }
                            return {
                                ...currentState,
                                [entry.key]: resolvedSource
                            };
                        });
                    });
            });

            return () => {
                cancelled = true;
            };
        }, [alphabet.id, alphabetConfig.type, previewEntries, alphabetsService]);

        React.useEffect(() => {
            if (typeof document === 'undefined' || typeof FontFace === 'undefined') {
                return;
            }
            if (!previewText || alphabetConfig.type !== 'font') {
                return;
            }
            try {
                const fontUrl = alphabetsService.getFontUrl(alphabet.id);
                void ensureAlphabetFontLoaded(alphabet.id, fontUrl).catch(error =>
                    console.error(`AlphabetsListWidget: Erreur de chargement de police ${alphabet.id}`, error)
                );
            } catch (error) {
                console.error(`AlphabetsListWidget: FontFace non disponible pour ${alphabet.id}`, error);
            }
        }, [alphabet.id, alphabetConfig.type, previewText, alphabetsService, fontFamily]);

        if (!previewText) {
            return null;
        }

        if (!alphabetConfig) {
            return (
                <div className='alpha-preview-unavailable'>
                    Prévisualisation indisponible
                </div>
            );
        }

        if (alphabetConfig.type === 'font') {
            return (
                <div className='alpha-preview-panel alpha-preview-panel--font'>
                    <span
                        className='alpha-preview-font'
                        style={{
                            fontFamily,
                            fontSize: `${fontSize}px`
                        }}
                    >
                        {characterArray.slice(0, MAX_FONT_PREVIEW_LENGTH).join('')}
                    </span>
                </div>
            );
        }

        const hasImageConfig = Boolean(alphabetConfig.imageDir && alphabetConfig.imageFormat);

        if (alphabetConfig.type === 'images' && hasImageConfig) {
            const size = Math.round(fontSize * 1.5);

            return (
                <div className='alpha-preview-panel alpha-preview-panel--images'>
                    {previewEntries.map(entry => {
                        const resolvedSource = resolvedPreviewSources[entry.key];

                        if (resolvedSource) {
                            return (
                                <img
                                    key={entry.key}
                                    src={resolvedSource}
                                    alt={entry.char}
                                    onError={() => {
                                        setResolvedPreviewSources(currentState => {
                                            if (currentState[entry.key] === null) {
                                                return currentState;
                                            }
                                            return {
                                                ...currentState,
                                                [entry.key]: null
                                            };
                                        });
                                    }}
                                    className='alpha-preview-image'
                                    style={{
                                        width: `${size}px`,
                                        height: `${size}px`
                                    }}
                                />
                            );
                        }
                        return (
                            <div
                                key={entry.key}
                                className='alpha-preview-image-fallback'
                                style={{
                                    width: `${size}px`,
                                    height: `${size}px`
                                }}
                            >
                                {entry.char}
                            </div>
                        );
                    })}
                </div>
            );
        }

        return (
            <div className='alpha-preview-unavailable alpha-preview-unavailable--spaced'>
                Prévisualisation non disponible pour ce type d'alphabet
            </div>
        );
    }
);
