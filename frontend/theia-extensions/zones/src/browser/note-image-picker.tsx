/**
 * Sélecteur d'image pour les notes du carnet : galerie de la cache + upload.
 *
 * Dialogue modal propre à l'éditeur de notes — l'image choisie (ou fraîchement
 * uploadée) est insérée en Markdown `![alt](/api/geocache-images/<id>/raw)`.
 * Les vignettes passent par le proxy `/raw` : uniforme, et les images distantes
 * non téléchargées restent visibles.
 */

import * as React from 'react';
import type { GeocacheImageV2Dto } from './geocache-images-panel';
import { resolveNoteImageUrl } from './note-image-url';

export interface NoteImagePickerProps {
    listImages: () => Promise<GeocacheImageV2Dto[]>;
    uploadImage: (file: File) => Promise<GeocacheImageV2Dto>;
    onSelect: (image: GeocacheImageV2Dto) => void;
    onClose: () => void;
}

const overlayStyle: React.CSSProperties = {
    position: 'fixed',
    inset: 0,
    zIndex: 9990,
    background: 'rgba(0, 0, 0, 0.45)',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
};

const panelStyle: React.CSSProperties = {
    background: 'var(--theia-editor-background)',
    border: '1px solid var(--theia-panel-border)',
    borderRadius: 6,
    width: 520,
    maxWidth: '92vw',
    maxHeight: '80vh',
    display: 'flex',
    flexDirection: 'column',
    boxShadow: '0 6px 24px rgba(0, 0, 0, 0.4)',
};

const headerStyle: React.CSSProperties = {
    display: 'flex',
    alignItems: 'center',
    gap: 8,
    padding: '10px 12px',
    borderBottom: '1px solid var(--theia-panel-border)',
    fontWeight: 600,
    fontSize: 13,
};

const gridStyle: React.CSSProperties = {
    display: 'grid',
    gridTemplateColumns: 'repeat(auto-fill, minmax(110px, 1fr))',
    gap: 8,
    padding: 12,
    overflowY: 'auto',
};

const thumbStyle: React.CSSProperties = {
    width: '100%',
    height: 90,
    objectFit: 'cover',
    borderRadius: 4,
    border: '1px solid var(--theia-panel-border)',
    cursor: 'pointer',
    display: 'block',
};

export function NoteImagePicker(props: NoteImagePickerProps): React.JSX.Element {
    const [images, setImages] = React.useState<GeocacheImageV2Dto[] | undefined>(undefined);
    const [error, setError] = React.useState<string | undefined>(undefined);
    const [uploading, setUploading] = React.useState(false);
    const fileInputRef = React.useRef<HTMLInputElement | null>(null);

    React.useEffect(() => {
        let cancelled = false;
        props.listImages().then(
            list => { if (!cancelled) { setImages(list); } },
            () => { if (!cancelled) { setError('Impossible de charger les images de la cache'); } }
        );
        return () => { cancelled = true; };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    React.useEffect(() => {
        const onKeyDown = (event: KeyboardEvent): void => {
            if (event.key === 'Escape') {
                props.onClose();
            }
        };
        window.addEventListener('keydown', onKeyDown);
        return () => window.removeEventListener('keydown', onKeyDown);
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    const handleUpload = async (file: File): Promise<void> => {
        setUploading(true);
        setError(undefined);
        try {
            const image = await props.uploadImage(file);
            // L'image uploadée est insérée directement : c'est l'intention évidente.
            props.onSelect(image);
        } catch (e) {
            setError('Échec de l\'envoi de l\'image');
        } finally {
            setUploading(false);
        }
    };

    return (
        <div style={overlayStyle} onClick={props.onClose}>
            <div style={panelStyle} onClick={event => event.stopPropagation()}>
                <div style={headerStyle}>
                    <span className='codicon codicon-file-media' aria-hidden='true' />
                    Insérer une image
                    <span style={{ flex: 1 }} />
                    <button
                        type='button'
                        className='theia-button secondary'
                        onClick={() => fileInputRef.current?.click()}
                        disabled={uploading}
                        style={{ fontSize: 11, padding: '2px 8px', display: 'inline-flex', alignItems: 'center', gap: 4 }}
                    >
                        <span className={`codicon ${uploading ? 'codicon-loading codicon-modifier-spin' : 'codicon-cloud-upload'}`} aria-hidden='true' />
                        {uploading ? 'Envoi…' : 'Envoyer un fichier'}
                    </button>
                    <input
                        ref={fileInputRef}
                        type='file'
                        accept='image/*'
                        style={{ display: 'none' }}
                        onChange={event => {
                            const file = event.target.files?.[0];
                            event.target.value = '';
                            if (file) {
                                void handleUpload(file);
                            }
                        }}
                    />
                    <button
                        type='button'
                        className='theia-button secondary'
                        onClick={props.onClose}
                        aria-label='Fermer'
                        style={{ fontSize: 11, padding: '2px 6px' }}
                    >
                        <span className='codicon codicon-close' aria-hidden='true' />
                    </button>
                </div>
                {error ? (
                    <div style={{ padding: '8px 12px', fontSize: 12, color: 'var(--theia-errorForeground)' }}>{error}</div>
                ) : undefined}
                {images === undefined && !error ? (
                    <div style={{ padding: 16, fontSize: 12, opacity: 0.7 }}>Chargement…</div>
                ) : undefined}
                {images !== undefined && images.length === 0 ? (
                    <div style={{ padding: 16, fontSize: 12, opacity: 0.7 }}>
                        Aucune image dans la galerie de cette cache — envoyez-en une ou collez une capture dans la note.
                    </div>
                ) : undefined}
                {images && images.length > 0 ? (
                    <div style={gridStyle}>
                        {images.map(image => (
                            <img
                                key={image.id}
                                src={resolveNoteImageUrl(`/api/geocache-images/${image.id}/raw`)}
                                alt={image.title || `Image ${image.id}`}
                                title={image.title || `Image ${image.id}`}
                                style={thumbStyle}
                                onClick={() => props.onSelect(image)}
                            />
                        ))}
                    </div>
                ) : undefined}
            </div>
        </div>
    );
}
