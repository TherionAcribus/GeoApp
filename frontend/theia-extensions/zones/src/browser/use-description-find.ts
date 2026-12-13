import * as React from 'react';

const MAX_MATCHES = 500;
const HIGHLIGHT_NAME = 'geo-desc-current';

interface CssHighlight { add(r: Range): void; delete(r: Range): void }
interface CssHighlights { get(name: string): CssHighlight | undefined; set(name: string, h: CssHighlight): void }
const highlightsRegistry = (): CssHighlights | undefined => (CSS as unknown as { highlights?: CssHighlights }).highlights;

export interface DescriptionFindState {
    matchCount: number;
    capped: boolean;
    matchIndex: number;
    stepMatch: (delta: number) => void;
}

/**
 * Recherche littérale locale dans le listing : Unicode-safe via RegExp 'giu'
 * (les offsets en code units restent cohérents avec le DOM), surbrillance de
 * l'occurrence active uniquement via l'API CSS Custom Highlight, repli sur la
 * sélection native quand l'API manque.
 */
export function useDescriptionFind(
    listingWrapRef: React.RefObject<HTMLDivElement | null>,
    query: string,
    findOpen: boolean,
    mode: string,
    expanded: boolean,
    sanitizedHtml: string,
): DescriptionFindState {
    const [ranges, setRanges] = React.useState<Range[]>([]);
    const [matchIndex, setMatchIndex] = React.useState(-1);
    const [capped, setCapped] = React.useState(false);
    const ownedSelectionRef = React.useRef(false);

    // Recalcule les occurrences à chaque changement de requête/DOM du listing.
    React.useEffect(() => {
        const root = listingWrapRef.current;
        const q = query;
        setMatchIndex(-1);
        setCapped(false);
        if (!findOpen || !root || !q.trim()) {
            setRanges([]);
            return;
        }

        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
            acceptNode(node) {
                const el = (node as Text).parentElement;
                if (!el) { return NodeFilter.FILTER_REJECT; }
                if (el.closest('script,style,noscript')) { return NodeFilter.FILTER_REJECT; }
                if (typeof el.checkVisibility === 'function' &&
                    !el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true } as CheckVisibilityOptions)) {
                    return NodeFilter.FILTER_REJECT;
                }
                return NodeFilter.FILTER_ACCEPT;
            }
        });

        const pattern = new RegExp(q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'giu');
        const next: Range[] = [];
        let truncated = false;
        let node = walker.nextNode();
        while (node) {
            const text = node.nodeValue || '';
            for (const m of text.matchAll(pattern)) {
                if (next.length >= MAX_MATCHES) { truncated = true; break; }
                const r = document.createRange();
                r.setStart(node, m.index!);
                r.setEnd(node, m.index! + m[0].length);
                next.push(r);
            }
            if (truncated) { break; }
            node = walker.nextNode();
        }
        setRanges(next);
        setCapped(truncated);
        setMatchIndex(next.length ? 0 : -1);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [query, sanitizedHtml, mode, expanded, findOpen]);

    // Surbrillance : occurrence active uniquement ; delete exactement la plage
    // ajoutée au nettoyage. Repli : sélection native, retirée seulement si elle
    // est encore la nôtre.
    const activeRange = matchIndex >= 0 ? ranges[matchIndex] : undefined;
    React.useEffect(() => {
        if (!activeRange) { return undefined; }
        const reg = highlightsRegistry();
        if (reg) {
            let highlight = reg.get(HIGHLIGHT_NAME);
            if (!highlight) {
                highlight = new (window as unknown as { Highlight: new () => CssHighlight }).Highlight();
                reg.set(HIGHLIGHT_NAME, highlight);
            }
            highlight.add(activeRange);
            return () => {
                try { highlight.delete(activeRange); } catch { /* déjà retirée */ }
            };
        }
        const sel = window.getSelection();
        if (sel) {
            sel.removeAllRanges();
            sel.addRange(activeRange);
            ownedSelectionRef.current = true;
            return () => {
                if (ownedSelectionRef.current && sel.rangeCount > 0 && sel.getRangeAt(0) === activeRange) {
                    sel.removeAllRanges();
                }
                ownedSelectionRef.current = false;
            };
        }
        return undefined;
    }, [activeRange]);

    // Amène l'occurrence active dans le viewport : on parcourt les ancêtres du
    // nœud jusqu'au conteneur scrollable englobant (dialog ou widget détails,
    // jamais le body), en ne déplaçant que les axes qui débordent réellement.
    // La rect est relue dans la boucle (le scroll d'un ancêtre décale la suivante).
    React.useEffect(() => {
        if (!activeRange) { return; }
        const el = activeRange.startContainer.parentElement;
        if (!el) { return; }
        const controls = listingWrapRef.current?.closest('.geo-desc')?.querySelector<HTMLElement>('.geo-desc__controls');
        for (let parent: HTMLElement | null = el;
            parent && parent !== document.body;
            parent = parent.parentElement) {
            const isViewport = parent.matches('.geo-desc--dialog,.theia-geocache-details-widget');
            const prect = parent.getBoundingClientRect();
            const rect = activeRange.getBoundingClientRect();
            if (rect.width === 0 && rect.height === 0) { return; }
            const stickyReserve = isViewport
                ? (controls?.offsetHeight ?? 0)
                    + (parent.matches('.geo-desc--dialog')
                        ? 0
                        : parseFloat(getComputedStyle(controls ?? parent).getPropertyValue('--gcd-toolbar-height')) || 0)
                    + 8
                : 0;
            let dy = 0;
            if (parent.scrollHeight > parent.clientHeight) {
                if (rect.top < prect.top + stickyReserve) {
                    dy = rect.top - prect.top - stickyReserve;
                } else if (rect.bottom > prect.bottom - 8) {
                    dy = rect.bottom - prect.bottom + 8;
                }
            }
            let dx = 0;
            if (parent.scrollWidth > parent.clientWidth) {
                if (rect.left < prect.left + 8) {
                    dx = rect.left - prect.left - 8;
                } else if (rect.right > prect.right - 8) {
                    dx = rect.right - prect.right + 8;
                }
            }
            if (dy || dx) {
                parent.scrollBy({ top: dy, left: dx, behavior: 'instant' as ScrollBehavior });
            }
            if (isViewport) { return; }
        }
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [activeRange]);

    const stepMatch = React.useCallback((delta: number) => {
        const n = ranges.length;
        if (!n) { return; }
        setMatchIndex(i => (i + delta + n) % n);
    }, [ranges.length]);

    return { matchCount: ranges.length, capped, matchIndex, stepMatch };
}
