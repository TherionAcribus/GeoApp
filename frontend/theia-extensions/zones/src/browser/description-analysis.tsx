import * as React from 'react';
import { Button } from 'geoapp-ui';

interface AnalysisCategory {
    title: string;
    items: string[];
}

const PAGE_SIZE = 50;
const SKIP_TAGS = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT']);

const truncate = (text: string, max = 80): string =>
    text.length > max ? `${text.slice(0, max)}…` : text;

const normalizeColor = (value: string): string => value.replace(/\s+/g, '').toLowerCase();

/** Dimension explicitement minuscule (px uniquement — jamais %, em, auto). */
const tinyDimension = (value: string): boolean => {
    const m = value.trim().match(/^(\d+(?:\.\d+)?)(px)?$/i);
    return Boolean(m && parseFloat(m[1]) > 0 && parseFloat(m[1]) <= 5);
};

/**
 * Analyse hors-ligne du HTML de la description : le contenu est injecté dans un
 * <template> inerte (jamais inséré dans le DOM, aucune ressource chargée) puis
 * parcouru pour remonter des pistes de résolution d'énigme.
 */
function analyzeDescription(html: string): AnalysisCategory[] {
    const comments: string[] = [];
    const hidden: string[] = [];
    const colors: string[] = [];
    const links: string[] = [];
    const images: string[] = [];

    const template = document.createElement('template');
    template.innerHTML = html;

    const walker = document.createTreeWalker(
        template.content,
        NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_COMMENT,
        {
            acceptNode(node) {
                if (node.nodeType === Node.COMMENT_NODE) {
                    return NodeFilter.FILTER_ACCEPT;
                }
                const el = node as HTMLElement;
                if (SKIP_TAGS.has(el.tagName)) {
                    return NodeFilter.FILTER_REJECT;
                }
                return NodeFilter.FILTER_ACCEPT;
            }
        } as NodeFilter
    );

    // textContent n'est lu que pour les éléments qui en ont besoin ; le texte
    // intégral garde la cassse/blancs d'origine (l'indice peut être à la fin).
    const rawTextOf = (el: HTMLElement): string => (el.textContent || '').trim();
    const excerptOf = (el: HTMLElement): string =>
        truncate(rawTextOf(el).replace(/\s+/g, ' ').trim());

    let node = walker.nextNode();
    while (node) {
        if (node.nodeType === Node.COMMENT_NODE) {
            const text = (node.nodeValue || '').trim();
            if (text) {
                // Texte intégral conservé : l'indice peut être à la fin du commentaire.
                comments.push(text);
            }
        } else {
            const el = node as HTMLElement;
            const tag = el.tagName;
            const inline = el.style;
            const colorRaw = (inline?.color || '').trim();
            const bgRaw = (inline?.backgroundColor || inline?.background || '').trim();
            const sameColor = Boolean(colorRaw && bgRaw && normalizeColor(colorRaw) === normalizeColor(bgRaw));

            // Texte potentiellement masqué — uniquement les masquages explicites
            // (valeurs de style exactes ; pas de demi-mesure comme opacity 0.8).
            if (
                el.hasAttribute('hidden') ||
                inline?.display === 'none' ||
                inline?.visibility === 'hidden' || inline?.visibility === 'collapse' ||
                inline?.opacity === '0' ||
                /^0(px|pt|em|rem|%)?$/i.test((inline?.fontSize || '').trim()) ||
                normalizeColor(colorRaw) === 'transparent' ||
                sameColor
            ) {
                const text = rawTextOf(el);
                if (text) {
                    hidden.push(text);
                }
            }

            // Couleurs inline
            const colorBits: string[] = [];
            if (colorRaw) { colorBits.push(`color: ${colorRaw}`); }
            if (bgRaw) { colorBits.push(`background: ${bgRaw}`); }
            const fontColor = el.getAttribute('color');
            if (tag === 'FONT' && fontColor) { colorBits.push(`color: ${fontColor.trim()}`); }
            if (colorBits.length) {
                const excerpt = excerptOf(el);
                if (excerpt) {
                    colors.push(`${colorBits.join(' ; ')} — « ${excerpt} »`);
                }
            }

            if (tag === 'A') {
                const href = el.getAttribute('href') || '';
                links.push(`${truncate((el.textContent || '').replace(/\s+/g, ' ').trim() || href)} → ${href}`);
            }

            if (tag === 'IMG') {
                const src = el.getAttribute('src') || '';
                const srcShown = src.startsWith('data:') ? 'data:…' : truncate(src, 60);
                const alt = (el.getAttribute('alt') || '').trim();
                const title = (el.getAttribute('title') || '').trim();
                const label = alt && title && alt !== title ? `${alt} / ${title}` : (alt || title || '(sans alt)');
                const wAttr = el.getAttribute('width') || '';
                const hAttr = el.getAttribute('height') || '';
                const wStyle = (inline?.width || '').trim();
                const hStyle = (inline?.height || '').trim();
                const w = wAttr || wStyle;
                const h = hAttr || hStyle;
                const tiny = tinyDimension(w) || tinyDimension(h);
                images.push(`${label} — ${srcShown}${tiny ? ` — image minuscule (${w || '?'}×${h || '?'})` : ''}`);
            }
        }
        node = walker.nextNode();
    }

    const categories: AnalysisCategory[] = [];
    if (comments.length) { categories.push({ title: 'Commentaires HTML', items: comments }); }
    if (hidden.length) { categories.push({ title: 'Texte potentiellement masqué', items: hidden }); }
    if (colors.length) { categories.push({ title: 'Couleurs', items: colors }); }
    if (links.length) { categories.push({ title: 'Liens', items: links }); }
    if (images.length) { categories.push({ title: 'Images', items: images }); }
    return categories;
}

export const DescriptionAnalysis: React.FC<{ html: string }> = ({ html }) => {
    const categories = React.useMemo(() => {
        try {
            return analyzeDescription(html);
        } catch (e) {
            console.warn('[DescriptionAnalysis] analyse impossible', e);
            return [] as AnalysisCategory[];
        }
    }, [html]);
    const [expanded, setExpanded] = React.useState<Record<string, boolean>>({});

    if (!html.trim()) {
        return null;
    }

    return (
        <div className='geo-desc-analysis'>
            <div className='geo-desc-analysis__hint'>Pistes à vérifier dans la version affichée</div>
            {categories.length === 0 ? (
                <p className='geo-desc-analysis__empty'>Aucun indice de mise en forme détecté.</p>
            ) : (
                categories.map(cat => {
                    const isOpen = !!expanded[cat.title];
                    const shownItems = isOpen ? cat.items : cat.items.slice(0, PAGE_SIZE);
                    return (
                        <details key={cat.title} className='geo-desc-analysis__cat'>
                            <summary>{cat.title} ({cat.items.length})</summary>
                            <ul>
                                {shownItems.map((item, i) => <li key={i}>{item}</li>)}
                            </ul>
                            {cat.items.length > PAGE_SIZE && !isOpen ? (
                                <Button variant='ghost' onClick={() => setExpanded({ ...expanded, [cat.title]: true })}>
                                    Afficher les {cat.items.length - PAGE_SIZE} éléments restants
                                </Button>
                            ) : undefined}
                        </details>
                    );
                })
            )}
        </div>
    );
};
