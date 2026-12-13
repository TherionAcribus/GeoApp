import * as React from 'react';
import { Button } from 'geoapp-ui';
import { readPosition } from './coordinate-display';

export type SelectionAction = 'plugins' | 'alphabets' | 'chat' | 'notes' | 'map' | 'calculator';

export interface DescriptionSelectionProps {
    /** Élément contenant le listing ; la sélection doit y être entièrement contenue. */
    surface: React.RefObject<HTMLDivElement | null>;
    /** Version du HTML affiché : toute variation invalide la sélection capturée. */
    source: string;
    onAction: (action: SelectionAction, text: string) => void | Promise<void>;
}

interface SelectionSnapshot {
    text: string;
    rect: { top: number; left: number; bottom: number };
}

const MATH_PLAUSIBLE = /^[\d\s.,()+\-*/^%!×÷]+$/;
const MATH_MAX_LEN = 160;
const ALPHABETS_MAX_LEN = 120;
const EDGE = 8;

const isPlausibleMath = (text: string): boolean =>
    text.length <= MATH_MAX_LEN && /\d/.test(text) && MATH_PLAUSIBLE.test(text);

const isOnScreen = (rect: DOMRect): boolean =>
    !(rect.width === 0 && rect.height === 0) &&
    rect.bottom >= 0 && rect.top <= window.innerHeight &&
    rect.right >= 0 && rect.left <= window.innerWidth;

const getListingSelection = (root: HTMLElement | null): { text: string; rect: DOMRect } | undefined => {
    if (!root) { return undefined; }
    const listing = root.querySelector('.geo-desc__listing');
    if (!listing) { return undefined; }
    const sel = document.getSelection();
    if (!sel || sel.isCollapsed || sel.rangeCount === 0) { return undefined; }
    const range = sel.getRangeAt(0);
    if (!listing.contains(range.startContainer) || !listing.contains(range.endContainer)) {
        return undefined;
    }
    const text = sel.toString();
    if (!text.trim()) { return undefined; }
    const rect = range.getBoundingClientRect();
    // Hors écran au moment de la sélection : pas de barre flottante orpheline.
    if (!isOnScreen(rect)) { return undefined; }
    return { text, rect };
};

/**
 * Barre contextuelle d'actions sur la sélection texte dans la description
 * (résolution de Mystery : plugins, alphabets, IA, notes, carte, calculatrice).
 * Rendue dans le top layer via popover natif pour fonctionner aussi dans le
 * <dialog> agrandi. Aucun effet réseau : le texte est capturé à la sélection.
 */
export const DescriptionSelection: React.FC<DescriptionSelectionProps> = ({ surface, source, onAction }) => {
    const [snapshot, setSnapshot] = React.useState<SelectionSnapshot | undefined>(undefined);
    const [status, setStatus] = React.useState('');
    const popoverRef = React.useRef<HTMLDivElement>(null);
    const rafRef = React.useRef(0);
    const keyboardFocusRef = React.useRef(false);
    const statusTimer = React.useRef<number | undefined>(undefined);

    const dismiss = React.useCallback(() => {
        cancelAnimationFrame(rafRef.current);
        setSnapshot(undefined);
        keyboardFocusRef.current = false;
    }, []);

    const refresh = React.useCallback(() => {
        const hit = getListingSelection(surface.current);
        if (!hit) {
            dismiss();
            return;
        }
        const next = { top: hit.rect.top, left: hit.rect.left, bottom: hit.rect.bottom };
        setSnapshot(prev =>
            (prev && prev.text === hit.text && prev.rect.top === next.top && prev.rect.left === next.left)
                ? prev
                : { text: hit.text, rect: next });
        setStatus('');
    }, [surface, dismiss]);

    const schedule = React.useCallback((fn: () => void) => {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = requestAnimationFrame(fn);
    }, []);

    const scheduleRefresh = React.useCallback(() => schedule(refresh), [schedule, refresh]);

    // Ne vide la sélection DOM que si elle est encore dans le listing : on
    // évite de rouvrir la barre au prochain selectionchange sans toucher une
    // sélection faite ailleurs entre-temps.
    const clearDomSelection = React.useCallback(() => {
        const listing = surface.current?.querySelector('.geo-desc__listing');
        const sel = document.getSelection();
        if (listing && sel && sel.rangeCount > 0) {
            const range = sel.getRangeAt(0);
            if (listing.contains(range.startContainer) && listing.contains(range.endContainer)) {
                sel.removeAllRanges();
            }
        }
    }, [surface]);

    // pointerdown hors listing/popover : la sélection va changer, on ferme sans
    // attendre le selectionchange (pas de pointerup global qui rouvrirait).
    const onPointerDownOutside = React.useCallback((e: PointerEvent) => {
        const listing = surface.current?.querySelector('.geo-desc__listing');
        const target = e.target as Node | null;
        if (target && listing?.contains(target)) { return; }
        if (target && popoverRef.current?.contains(target)) { return; }
        dismiss();
    }, [surface, dismiss]);

    React.useEffect(() => {
        document.addEventListener('selectionchange', scheduleRefresh);
        window.addEventListener('pointerdown', onPointerDownOutside, true);
        return () => {
            document.removeEventListener('selectionchange', scheduleRefresh);
            window.removeEventListener('pointerdown', onPointerDownOutside, true);
            cancelAnimationFrame(rafRef.current);
            window.clearTimeout(statusTimer.current);
        };
    }, [scheduleRefresh, onPointerDownOutside]);

    // Scroll/resize : repositionnement uniquement tant que la barre est
    // visible — jamais de réouverture après un Échap.
    const visible = snapshot !== undefined;
    React.useEffect(() => {
        if (!visible) { return undefined; }
        window.addEventListener('scroll', scheduleRefresh, true);
        window.addEventListener('resize', scheduleRefresh);
        return () => {
            window.removeEventListener('scroll', scheduleRefresh, true);
            window.removeEventListener('resize', scheduleRefresh);
        };
    }, [visible, scheduleRefresh]);

    // Nouvelle source HTML (variante, rechargement) : la sélection capturée
    // est périmée.
    React.useLayoutEffect(() => dismiss(), [source, dismiss]);

    // Alt+Entrée depuis le listing : focus sur la première action (clavier).
    // Échap (capture, avant le cancel du dialog) : ferme la barre et rend le focus.
    React.useEffect(() => {
        if (!snapshot) { return undefined; }
        const onKeyDown = (e: KeyboardEvent) => {
            if (e.key === 'Escape') {
                e.preventDefault();
                e.stopPropagation();
                const restore = keyboardFocusRef.current;
                dismiss();
                clearDomSelection();
                if (restore) {
                    surface.current?.focus({ preventScroll: true });
                }
            } else if (e.altKey && e.key === 'Enter') {
                e.preventDefault();
                e.stopPropagation();
                keyboardFocusRef.current = true;
                popoverRef.current?.querySelector<HTMLElement>('button')?.focus();
            }
        };
        window.addEventListener('keydown', onKeyDown, true);
        return () => window.removeEventListener('keydown', onKeyDown, true);
    }, [snapshot, surface, dismiss, clearDomSelection]);

    const showStatus = React.useCallback((message: string) => {
        setStatus(message);
        window.clearTimeout(statusTimer.current);
        statusTimer.current = window.setTimeout(() => setStatus(''), 4000);
    }, []);

    const dispatch = React.useCallback(async (action: SelectionAction) => {
        if (!snapshot) { return; }
        const text = snapshot.text;
        dismiss();
        clearDomSelection();
        if (action === 'calculator') {
            // Normalisation des opérateurs typographiques et de la virgule décimale.
            await onAction('calculator', text.replace(/×/g, '*').replace(/÷/g, '/').replace(/,/g, '.'));
            return;
        }
        await onAction(action, text);
    }, [snapshot, onAction, dismiss, clearDomSelection]);

    const copySelection = React.useCallback(async () => {
        if (!snapshot) { return; }
        const text = snapshot.text;
        try {
            await navigator.clipboard.writeText(text);
            showStatus('Sélection copiée.');
        } catch {
            showStatus('La copie a échoué.');
        }
    }, [snapshot, showStatus]);

    // Ouverture du popover puis positionnement mesuré (taille réelle, pas d'estimation).
    React.useLayoutEffect(() => {
        const el = popoverRef.current;
        if (!snapshot || !el) { return; }
        if (typeof el.showPopover === 'function' && !el.matches(':popover-open')) {
            try { el.showPopover(); } catch { /* déjà ouvert */ }
        }
        const { width, height } = el.getBoundingClientRect();
        const above = snapshot.rect.top - height - 6;
        el.style.top = `${Math.max(EDGE, Math.min(above >= EDGE ? above : snapshot.rect.bottom + 6, window.innerHeight - height - EDGE))}px`;
        el.style.left = `${Math.max(EDGE, Math.min(snapshot.rect.left, window.innerWidth - width - EDGE))}px`;
    }, [snapshot, status]);

    if (!snapshot) { return null; }

    const text = snapshot.text;
    const canMap = readPosition(undefined, undefined, text.trim()) !== undefined;
    const canCalc = isPlausibleMath(text);
    const canAlphabets = text.trim().length <= ALPHABETS_MAX_LEN;

    return (
        <div
            ref={popoverRef}
            popover='manual'
            role='group'
            aria-label='Actions sur la sélection'
            className='geo-sel-popover'
            onMouseDown={e => e.preventDefault()}
        >
            {status ? <div className='geo-sel-popover__status' role='status'>{status}</div> : undefined}
            <Button variant='ghost' aria-label='Copier la sélection' title='Copier la sélection' onClick={copySelection}>
                <span className='codicon codicon-copy' aria-hidden='true' /> Copier
            </Button>
            <Button variant='ghost' aria-label='Analyser avec les plugins' title='Analyser avec les plugins' onClick={() => void dispatch('plugins')}>
                <span className='codicon codicon-extensions' aria-hidden='true' /> Plugins
            </Button>
            {canAlphabets ? (
                <Button variant='ghost' aria-label='Chercher dans les alphabets' title='Chercher dans les alphabets' onClick={() => void dispatch('alphabets')}>
                    <span className='codicon codicon-symbol-text' aria-hidden='true' /> Alphabets
                </Button>
            ) : undefined}
            <Button variant='ghost' aria-label='Préparer une demande dans le chat' title='Préparer une demande dans le chat' onClick={() => void dispatch('chat')}>
                <span className='codicon codicon-sparkle' aria-hidden='true' /> IA
            </Button>
            <Button variant='ghost' aria-label='Ajouter au brouillon de note' title='Ajouter au brouillon de note' onClick={() => void dispatch('notes')}>
                <span className='codicon codicon-note' aria-hidden='true' /> Notes
            </Button>
            {canMap ? (
                <Button variant='ghost' aria-label='Afficher sur la carte' title='Afficher sur la carte' onClick={() => void dispatch('map')}>
                    <span className='codicon codicon-map' aria-hidden='true' /> Carte
                </Button>
            ) : undefined}
            {canCalc ? (
                <Button variant='ghost' aria-label='Envoyer à la calculatrice' title='Envoyer à la calculatrice' onClick={() => void dispatch('calculator')}>
                    <span className='codicon codicon-symbol-operator' aria-hidden='true' /> Calculatrice
                </Button>
            ) : undefined}
        </div>
    );
};
