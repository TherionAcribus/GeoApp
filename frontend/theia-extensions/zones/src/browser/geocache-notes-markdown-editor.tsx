/**
 * Zone de saisie Markdown des notes : barre d'outils + textarea + aperçu.
 *
 * Réutilise l'infrastructure Markdown de l'éditeur de logs (`log-markdown.ts`,
 * `MarkdownToolbar`, `MarkdownPreview`) afin que les notes et les logs partagent
 * exactement la même syntaxe et le même rendu — c'est la syntaxe de
 * Geocaching.com, ce qui compte puisqu'une note peut être poussée vers la note
 * personnelle GC.com.
 *
 * Contrairement à l'éditeur de logs (une barre d'outils unique pilotant la zone
 * de texte active), chaque zone de saisie de note embarque sa propre barre :
 * le widget des notes n'a donc rien à connaître du Markdown, tout l'état
 * d'édition (curseur, format sous le curseur, aperçu déplié) reste local.
 */

import * as React from 'react';
import { MarkdownFormatKind, noteImageMarkdown } from './log-markdown';
import { MarkdownPreview } from './log-editor/markdown-preview';
import { MarkdownToolbar } from './log-editor/markdown-toolbar';
import { NoteImagePicker } from './note-image-picker';
import type { GeocacheImageV2Dto } from './geocache-images-panel';
import {
    clampSelection,
    computeMarkdownFormatEdit,
    computeMarkdownPrefixEdit,
    computePrefixSelection,
    detectCaretFormat
} from './log-editor/markdown-editor-helpers';

/** Accès aux images de la galerie, fourni par le widget (qui connaît la cache). */
export interface NoteImageSupport {
    listImages: () => Promise<GeocacheImageV2Dto[]>;
    uploadImage: (file: File) => Promise<GeocacheImageV2Dto>;
}

export interface NotesMarkdownEditorProps {
    value: string;
    onChange: (value: string) => void;
    onKeyDown?: (event: React.KeyboardEvent<HTMLTextAreaElement>) => void;
    placeholder?: string;
    rows?: number;
    autoFocus?: boolean;
    /** Désactive la barre d'outils (pendant un envoi en cours, par exemple). */
    disabled?: boolean;
    /** Préfixe des clés React de l'aperçu : doit être unique par zone de saisie. */
    previewKeyPrefix: string;
    /** Rendu entre la zone de texte et l'aperçu (compteur de caractères, boutons). */
    footer?: React.ReactNode;
    textareaStyle?: React.CSSProperties;
    /** Images dans la note : bouton d'insertion + collage presse-papier. */
    imageSupport?: NoteImageSupport;
}

const editorColumnStyle: React.CSSProperties = { display: 'flex', flexDirection: 'column', gap: 6 };

const toolbarRowStyle: React.CSSProperties = {
    display: 'flex',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: 4
};

const defaultTextareaStyle: React.CSSProperties = {
    width: '100%',
    resize: 'vertical',
    padding: 8,
    borderRadius: 4,
    border: '1px solid var(--theia-panel-border)',
    fontFamily: 'inherit',
    fontSize: 13
};

export function NotesMarkdownEditor(props: NotesMarkdownEditorProps): React.JSX.Element {
    const textAreaRef = React.useRef<HTMLTextAreaElement | null>(null);
    // Sélection à restaurer après l'application d'un format : la valeur est
    // contrôlée par le widget, on ne peut repositionner le curseur qu'une fois
    // le nouveau texte descendu dans le DOM.
    const pendingSelectionRef = React.useRef<{ start: number; end: number } | undefined>(undefined);
    const [caretFormat, setCaretFormat] = React.useState<MarkdownFormatKind | undefined>(undefined);
    const [isFocused, setIsFocused] = React.useState(false);
    const [isPreviewOpen, setIsPreviewOpen] = React.useState(false);

    // Pas de tableau de dépendances : le widget parent peut re-rendre sans que
    // `value` change (autre frappe, autre note), et une sélection en attente doit
    // être consommée dès le premier rendu qui suit, quelle qu'en soit la cause.
    React.useLayoutEffect(() => {
        const pending = pendingSelectionRef.current;
        const textArea = textAreaRef.current;
        if (!pending || !textArea) {
            return;
        }
        pendingSelectionRef.current = undefined;
        const selection = clampSelection(pending.start, pending.end, textArea.value.length);
        textArea.focus();
        textArea.setSelectionRange(selection.start, selection.end);
    });

    const getSelection = (): { start: number; end: number } => {
        const textArea = textAreaRef.current;
        if (!textArea) {
            return { start: props.value.length, end: props.value.length };
        }
        return { start: textArea.selectionStart, end: textArea.selectionEnd };
    };

    const handleApplyFormat = (kind: MarkdownFormatKind, placeholder: string): void => {
        const { start, end } = getSelection();
        const edit = computeMarkdownFormatEdit(props.value, start, end, kind, placeholder);
        pendingSelectionRef.current = { start: edit.selectionStart, end: edit.selectionEnd };
        setCaretFormat(detectCaretFormat(edit.value, edit.selectionStart));
        props.onChange(edit.value);
    };

    const handleApplyPrefix = (prefix: string, placeholder: string): void => {
        const { start, end } = getSelection();
        const result = computeMarkdownPrefixEdit(props.value, start, end, prefix, placeholder);
        const selection = computePrefixSelection(result, prefix, placeholder);
        pendingSelectionRef.current = selection;
        props.onChange(result.value);
    };

    const refreshCaretFormat = (event: React.SyntheticEvent<HTMLTextAreaElement>): void => {
        const textArea = event.currentTarget;
        const next = detectCaretFormat(textArea.value, textArea.selectionStart ?? 0);
        if (next !== caretFormat) {
            setCaretFormat(next);
        }
    };

    // ─── Images ────────────────────────────────────────────────────────────
    const [isImagePickerOpen, setIsImagePickerOpen] = React.useState(false);
    const [imageBusy, setImageBusy] = React.useState(false);
    const [imageError, setImageError] = React.useState<string | undefined>(undefined);

    /** Insère un fragment à la place de la sélection, curseur après le fragment. */
    const insertAtSelection = (fragment: string): void => {
        const { start, end } = getSelection();
        const next = props.value.slice(0, start) + fragment + props.value.slice(end);
        const caret = start + fragment.length;
        pendingSelectionRef.current = { start: caret, end: caret };
        props.onChange(next);
    };

    const insertImage = (image: GeocacheImageV2Dto): void => {
        insertAtSelection(noteImageMarkdown(image.id, image.title || ''));
        setIsImagePickerOpen(false);
    };

    const uploadAndInsertImage = async (file: File): Promise<void> => {
        if (!props.imageSupport) {
            return;
        }
        setImageBusy(true);
        setImageError(undefined);
        try {
            const image = await props.imageSupport.uploadImage(file);
            insertAtSelection(noteImageMarkdown(image.id, image.title || ''));
        } catch (error) {
            console.error('[NotesMarkdownEditor] Image upload failed:', error);
            setImageError('Échec de l\'envoi de l\'image');
        } finally {
            setImageBusy(false);
        }
    };

    const handlePaste = (event: React.ClipboardEvent<HTMLTextAreaElement>): void => {
        if (!props.imageSupport) {
            return;
        }
        const items = event.clipboardData?.items;
        if (!items) {
            return;
        }
        for (let index = 0; index < items.length; index++) {
            const item = items[index];
            if (item.kind === 'file' && item.type.startsWith('image/')) {
                const file = item.getAsFile();
                if (file) {
                    // La capture du presse-papier remplace la copie de texte :
                    // on ne veut pas insérer le texte de remplacement éventuel.
                    event.preventDefault();
                    void uploadAndInsertImage(file);
                    return;
                }
            }
        }
    };

    return (
        <div style={editorColumnStyle}>
            <div style={toolbarRowStyle}>
                <MarkdownToolbar
                    activeCaretFormat={caretFormat}
                    isActive={isFocused}
                    disabled={props.disabled === true}
                    onApplyFormat={handleApplyFormat}
                    onApplyPrefix={handleApplyPrefix}
                />
                {props.imageSupport ? (
                    <button
                        type='button'
                        onClick={() => setIsImagePickerOpen(true)}
                        disabled={props.disabled === true || imageBusy}
                        className='geo-carnet__action'
                        title='Insérer une image (galerie ou fichier — collage direct possible)'
                        aria-label='Insérer une image'
                        style={{ display: 'inline-flex', alignItems: 'center' }}
                    >
                        <span className={`codicon ${imageBusy ? 'codicon-loading codicon-modifier-spin' : 'codicon-file-media'}`} aria-hidden='true' />
                    </button>
                ) : undefined}
                {imageError ? (
                    <span style={{ fontSize: 11, color: 'var(--theia-errorForeground)' }}>{imageError}</span>
                ) : undefined}
            </div>
            <textarea
                ref={textAreaRef}
                value={props.value}
                onChange={event => props.onChange(event.target.value)}
                onKeyDown={props.onKeyDown}
                onPaste={handlePaste}
                onSelect={refreshCaretFormat}
                onFocus={() => setIsFocused(true)}
                onBlur={() => setIsFocused(false)}
                placeholder={props.placeholder}
                rows={props.rows ?? 3}
                autoFocus={props.autoFocus}
                style={props.textareaStyle ?? defaultTextareaStyle}
            />
            {props.footer}
            <MarkdownPreview
                text={props.value}
                keyPrefix={props.previewKeyPrefix}
                isOpen={isPreviewOpen}
                onToggle={setIsPreviewOpen}
            />
            {isImagePickerOpen && props.imageSupport ? (
                <NoteImagePicker
                    listImages={props.imageSupport.listImages}
                    uploadImage={props.imageSupport.uploadImage}
                    onSelect={insertImage}
                    onClose={() => setIsImagePickerOpen(false)}
                />
            ) : undefined}
        </div>
    );
}
