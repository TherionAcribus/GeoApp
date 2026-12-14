import type { GeocacheImageV2Dto } from './geocache-images-panel';
import { hasNotableStegFeature } from './geocache-images-steg';

/** Filtre de la grille : indépendant de `visibleImages` (domaines masqués),
 * pour ne jamais casser le brouillon, la sélection ou la sélection chat. */
export type GalleryFilter = 'all' | 'original' | 'derived' | 'analyzed';

/** « Analysée » : un résultat exploitable existe (OCR, QR, EXIF utile ou indice stégano). */
export const isAnalyzedImage = (
    img: GeocacheImageV2Dto,
    hasUsefulExifFeature: (image: GeocacheImageV2Dto | null | undefined) => boolean
): boolean =>
    Boolean((img.ocr_text || '').trim())
    || Boolean((img.qr_payload || '').trim())
    || hasUsefulExifFeature(img)
    || hasNotableStegFeature(img);

/** Remonte la chaîne `parent_image_id` jusqu'à la vraie racine.
 *  Retourne undefined si le parent manque (hors `byId`) ou si la chaîne
 *  boucle — jamais d'exception, jamais de boucle infinie. */
export const galleryRoot = (
    image: GeocacheImageV2Dto,
    byId: ReadonlyMap<number, GeocacheImageV2Dto>
): GeocacheImageV2Dto | undefined => {
    let current: GeocacheImageV2Dto | undefined = image;
    const seen = new Set<number>();
    while (current) {
        if (seen.has(current.id)) {
            return undefined;
        }
        seen.add(current.id);
        const parentId = current.parent_image_id;
        if (parentId === null || parentId === undefined) {
            return current;
        }
        current = byId.get(parentId);
    }
    return undefined;
};

export interface GalleryComparison {
    /** Image originale (racine réelle) de la paire, elle-même visible. */
    original: GeocacheImageV2Dto;
    /** Toutes les dérivées visibles de cette racine, y compris imbriquées. */
    derived: GeocacheImageV2Dto[];
}

/** Paire(s) de comparaison pour une image : uniquement parmi les images
 *  éligibles (visibles — les domaines masqués ne ressurgissent jamais).
 *  Une dérivée se compare à son original ; une racine offre tous ses
 *  descendants. undefined si aucune paire réelle n'existe. */
export const comparisonPairs = (
    image: GeocacheImageV2Dto,
    availableImages: ReadonlyArray<GeocacheImageV2Dto>
): GalleryComparison | undefined => {
    const byId = new Map(availableImages.map(img => [img.id, img]));
    const root = galleryRoot(image, byId);
    if (!root) {
        return undefined;
    }
    // Tous les descendants de la racine, directement ou via des dérivées
    // imbriquées, restreints aux images visibles.
    const derived = availableImages.filter(img => {
        if (img.id === root.id) {
            return false;
        }
        return galleryRoot(img, byId)?.id === root.id;
    });
    if (!derived.length) {
        return undefined;
    }
    return { original: root, derived };
};
