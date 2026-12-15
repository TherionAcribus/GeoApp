// Atelier stégano (spec : documentation/steganographie-spec.md, lot 2).
// Exploration visuelle à la StegSolve : plans de bits, canaux, transparence,
// inspection d'un pixel. Toutes les vues sont calculées par le backend
// (`/api/geocache-images/<id>/steg/...`) : un <canvas> perdrait le RVB des
// pixels transparents et appliquerait le profil couleur du fichier.

import * as React from 'react';
import { inject, injectable } from '@theia/core/shared/inversify';
import { ReactWidget } from '@theia/core/lib/browser/widgets/react-widget';
import { StatefulWidget } from '@theia/core/lib/browser/shell/shell-layout-restorer';
import { MessageService } from '@theia/core/lib/common/message-service';
import '../../src/browser/style/geocache-steg-workshop.css';

export interface StegWorkshopContext {
    backendBaseUrl: string;
    geocacheId: number;
    imageId: number;
    imageTitle?: string;
}

interface WorkshopViewParams {
    t: string;
    c?: string;
    bit?: number;
}

interface WorkshopView {
    id: string;
    label: string;
    params: WorkshopViewParams;
}

interface WorkshopChannel {
    id: string;
    label: string;
    bits: number;
}

interface WorkshopInfo {
    format: string | null;
    width: number;
    height: number;
    mode: string | null;
    bit_depth: number | null;
    frame_count: number;
    channels: WorkshopChannel[];
    views: WorkshopView[];
    warnings: string[];
}

interface PixelInfo {
    x: number;
    y: number;
    values: { channel: string; label: string; value: number; bits: number; binary: string }[];
    hex: string;
    alpha: number;
}

interface ActionResult {
    title: string;
    text?: string;
}

type BusyAction = 'derive' | 'qr' | 'ocr' | null;

const MIN_ZOOM = 0.05;
const MAX_ZOOM = 32;
const DRAG_THRESHOLD = 4;

@injectable()
export class GeocacheStegWorkshopWidget extends ReactWidget implements StatefulWidget {
    static readonly ID = 'geocache.steg.workshop.widget';

    protected context: StegWorkshopContext | null = null;

    constructor(@inject(MessageService) protected readonly messages: MessageService) {
        super();
        this.id = GeocacheStegWorkshopWidget.ID;
        this.title.label = 'Atelier stégano';
        this.title.caption = 'Atelier stégano';
        this.title.closable = true;
        this.title.iconClass = 'codicon codicon-eye';
        this.addClass('geoapp-steg-workshop-widget');
        this.node.tabIndex = 0;
    }

    setContext(context: StegWorkshopContext): void {
        this.context = context;
        const name = context.imageTitle ? context.imageTitle : `#${context.imageId}`;
        this.title.label = `Stégano — ${name}`;
        this.title.caption = `Atelier stégano : ${name}`;
        this.update();
    }

    protected override onActivateRequest(msg: any): void {
        super.onActivateRequest(msg);
        this.node.focus();
    }

    // Restauration de l'onglet au redémarrage de l'application.
    storeState(): object | undefined {
        return this.context ?? undefined;
    }

    restoreState(state: object): void {
        const context = state as Partial<StegWorkshopContext>;
        if (context && typeof context.imageId === 'number' && typeof context.geocacheId === 'number' && context.backendBaseUrl) {
            this.setContext(context as StegWorkshopContext);
        }
    }

    protected render(): React.ReactNode {
        if (!this.context) {
            return <div className='geoapp-steg-workshop-empty'>Aucune image.</div>;
        }
        return (
            <StegWorkshopView
                key={`${this.context.imageId}`}
                context={this.context}
                hostNode={this.node}
                messages={this.messages}
            />
        );
    }
}

interface StegWorkshopViewProps {
    context: StegWorkshopContext;
    hostNode: HTMLElement;
    messages: MessageService;
}

const viewQuery = (params: WorkshopViewParams, frame: number): string => {
    const query = new URLSearchParams({ t: params.t, frame: String(frame) });
    if (params.c !== undefined) {
        query.set('c', params.c);
    }
    if (params.bit !== undefined) {
        query.set('bit', String(params.bit));
    }
    return query.toString();
};

const readError = async (res: Response): Promise<string> => {
    try {
        const body = await res.json() as { error?: string };
        return body.error || `HTTP ${res.status}`;
    } catch {
        return `HTTP ${res.status}`;
    }
};

const StegWorkshopView: React.FC<StegWorkshopViewProps> = ({ context, hostNode, messages }) => {
    const { backendBaseUrl, geocacheId, imageId } = context;
    const apiBase = `${backendBaseUrl}/api/geocache-images/${imageId}/steg`;

    const [info, setInfo] = React.useState<WorkshopInfo | null>(null);
    const [error, setError] = React.useState<string | null>(null);
    const [frame, setFrame] = React.useState(0);
    const [viewIndex, setViewIndex] = React.useState(0);
    const [zoom, setZoom] = React.useState<number | null>(null);
    const [invertDisplay, setInvertDisplay] = React.useState(false);
    const [imageLoading, setImageLoading] = React.useState(true);
    const [imageError, setImageError] = React.useState<string | null>(null);
    const [pixel, setPixel] = React.useState<PixelInfo | null>(null);
    const [busy, setBusy] = React.useState<BusyAction>(null);
    const [actionResult, setActionResult] = React.useState<ActionResult | null>(null);

    const stageRef = React.useRef<HTMLDivElement | null>(null);
    const imgRef = React.useRef<HTMLImageElement | null>(null);
    const dragRef = React.useRef<{ x: number; y: number; left: number; top: number; moved: boolean } | null>(null);
    const pendingScrollRef = React.useRef<{ left: number; top: number } | null>(null);
    const currentViewIdRef = React.useRef<string | null>(null);

    // Chargement des informations (et des vues propres à la frame).
    React.useEffect(() => {
        let cancelled = false;
        setError(null);
        fetch(`${apiBase}/info?frame=${frame}`, { credentials: 'include' })
            .then(async res => {
                if (!res.ok) {
                    throw new Error(await readError(res));
                }
                return res.json() as Promise<WorkshopInfo>;
            })
            .then(next => {
                if (cancelled) {
                    return;
                }
                setInfo(next);
                // Garde la même vue en changeant de frame quand elle existe encore.
                const keep = currentViewIdRef.current ? next.views.findIndex(v => v.id === currentViewIdRef.current) : -1;
                setViewIndex(keep >= 0 ? keep : 0);
            })
            .catch(e => {
                if (!cancelled) {
                    setError(String(e instanceof Error ? e.message : e));
                }
            });
        return () => { cancelled = true; };
    }, [apiBase, frame]);

    const views = info?.views ?? [];
    const view = views[Math.min(viewIndex, Math.max(0, views.length - 1))] as WorkshopView | undefined;
    currentViewIdRef.current = view?.id ?? null;
    const imageUrl = view ? `${apiBase}/render?${viewQuery(view.params, frame)}` : '';

    React.useEffect(() => {
        setImageLoading(true);
        setImageError(null);
    }, [imageUrl]);

    // Précharge les vues voisines : les flèches répondent sans attente.
    React.useEffect(() => {
        if (!views.length) {
            return;
        }
        for (const offset of [1, -1, 2]) {
            const neighbour = views[(viewIndex + offset + views.length) % views.length];
            const img = new Image();
            img.src = `${apiBase}/render?${viewQuery(neighbour.params, frame)}`;
        }
    }, [views, viewIndex, apiBase, frame]);

    const goTo = React.useCallback((delta: number) => {
        if (!views.length) {
            return;
        }
        setViewIndex(index => (index + delta + views.length) % views.length);
    }, [views.length]);

    const jumpToView = React.useCallback((params: WorkshopViewParams) => {
        const index = views.findIndex(v => v.params.t === params.t && v.params.c === params.c && v.params.bit === params.bit);
        if (index >= 0) {
            setViewIndex(index);
        }
    }, [views]);

    // Clavier : écouté sur le nœud du widget (qui reçoit le focus à l'activation).
    React.useEffect(() => {
        const onKeyDown = (event: KeyboardEvent): void => {
            const target = event.target as HTMLElement | null;
            if (target && ['INPUT', 'SELECT', 'TEXTAREA'].includes(target.tagName)) {
                return;
            }
            if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
                goTo(1);
            } else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
                goTo(-1);
            } else if (event.key === '0') {
                setZoom(null);
            } else if (event.key === '1') {
                setZoom(1);
            } else if (event.key === 'i' || event.key === 'I') {
                setInvertDisplay(value => !value);
            } else {
                return;
            }
            event.preventDefault();
        };
        hostNode.addEventListener('keydown', onKeyDown);
        return () => hostNode.removeEventListener('keydown', onKeyDown);
    }, [hostNode, goTo]);

    // Zoom à la molette autour du curseur (écouteur natif pour pouvoir bloquer le défilement).
    React.useEffect(() => {
        const stage = stageRef.current;
        if (!stage) {
            return;
        }
        const onWheel = (event: WheelEvent): void => {
            const img = imgRef.current;
            if (!img || !img.naturalWidth) {
                return;
            }
            event.preventDefault();
            const rect = img.getBoundingClientRect();
            const current = rect.width / img.naturalWidth;
            const factor = event.deltaY < 0 ? 1.25 : 0.8;
            const next = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, current * factor));
            // Point de l'image sous le curseur, à garder immobile après le zoom.
            const imageX = (event.clientX - rect.left) / current;
            const imageY = (event.clientY - rect.top) / current;
            const stageRect = stage.getBoundingClientRect();
            const cursorX = event.clientX - stageRect.left;
            const cursorY = event.clientY - stageRect.top;
            pendingScrollRef.current = { left: imageX * next - cursorX, top: imageY * next - cursorY };
            setZoom(next);
        };
        stage.addEventListener('wheel', onWheel, { passive: false });
        return () => stage.removeEventListener('wheel', onWheel);
    }, [info]);

    React.useLayoutEffect(() => {
        const stage = stageRef.current;
        const pending = pendingScrollRef.current;
        if (stage && pending) {
            stage.scrollLeft = Math.max(0, pending.left);
            stage.scrollTop = Math.max(0, pending.top);
            pendingScrollRef.current = null;
        }
    }, [zoom]);

    const inspectPixel = React.useCallback(async (clientX: number, clientY: number) => {
        const img = imgRef.current;
        if (!img || !img.naturalWidth) {
            return;
        }
        const rect = img.getBoundingClientRect();
        const x = Math.floor((clientX - rect.left) / rect.width * img.naturalWidth);
        const y = Math.floor((clientY - rect.top) / rect.height * img.naturalHeight);
        if (x < 0 || y < 0 || x >= img.naturalWidth || y >= img.naturalHeight) {
            return;
        }
        try {
            const res = await fetch(`${apiBase}/pixel?x=${x}&y=${y}&frame=${frame}`, { credentials: 'include' });
            if (!res.ok) {
                throw new Error(await readError(res));
            }
            setPixel(await res.json() as PixelInfo);
        } catch (e) {
            messages.error(`Pixel illisible : ${String(e)}`);
        }
    }, [apiBase, frame, messages]);

    const onMouseDown = (event: React.MouseEvent<HTMLDivElement>): void => {
        if (event.button !== 0 || !stageRef.current) {
            return;
        }
        dragRef.current = {
            x: event.clientX,
            y: event.clientY,
            left: stageRef.current.scrollLeft,
            top: stageRef.current.scrollTop,
            moved: false,
        };
    };

    const onMouseMove = (event: React.MouseEvent<HTMLDivElement>): void => {
        const drag = dragRef.current;
        const stage = stageRef.current;
        if (!drag || !stage) {
            return;
        }
        const dx = event.clientX - drag.x;
        const dy = event.clientY - drag.y;
        if (!drag.moved && Math.abs(dx) + Math.abs(dy) < DRAG_THRESHOLD) {
            return;
        }
        drag.moved = true;
        stage.scrollLeft = drag.left - dx;
        stage.scrollTop = drag.top - dy;
    };

    const onMouseUp = (event: React.MouseEvent<HTMLDivElement>): void => {
        const drag = dragRef.current;
        dragRef.current = null;
        if (drag && !drag.moved && event.target === imgRef.current) {
            void inspectPixel(event.clientX, event.clientY);
        }
    };

    // ------------------------------------------------------------------
    // Actions sur la vue en cours
    // ------------------------------------------------------------------

    const notifyGallery = (): void => {
        window.dispatchEvent(new CustomEvent('geoapp-geocache-images-updated', { detail: { geocacheId } }));
    };

    const deriveCurrentView = async (): Promise<any> => {
        if (!view) {
            throw new Error('Aucune vue');
        }
        const res = await fetch(`${apiBase}/derive`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            credentials: 'include',
            body: JSON.stringify({ ...view.params, frame }),
        });
        if (!res.ok) {
            throw new Error(await readError(res));
        }
        return res.json();
    };

    const resolveUrl = (url: string): string => (url.startsWith('http') ? url : `${backendBaseUrl}${url.startsWith('/') ? '' : '/'}${url}`);

    const runImagePlugin = async (pluginName: 'qr_code_detector' | 'easyocr_ocr', derived: any): Promise<any> => {
        const res = await fetch(`${backendBaseUrl}/api/plugins/${pluginName}/execute`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            credentials: 'include',
            body: JSON.stringify({
                inputs: { geocache_id: geocacheId, images: [{ url: resolveUrl(derived.url) }], language: 'auto' },
            }),
        });
        if (!res.ok) {
            throw new Error(await readError(res));
        }
        return res.json();
    };

    const patchImage = async (id: number, payload: Record<string, unknown>): Promise<void> => {
        const res = await fetch(`${backendBaseUrl}/api/geocache-images/${id}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            credentials: 'include',
            body: JSON.stringify(payload),
        });
        if (!res.ok) {
            throw new Error(await readError(res));
        }
    };

    const runAction = async (action: Exclude<BusyAction, null>): Promise<void> => {
        if (busy || !view) {
            return;
        }
        setBusy(action);
        try {
            const derived = await deriveCurrentView();
            const derivedName = derived.title || `#${derived.id}`;
            if (action === 'derive') {
                setActionResult({ title: `Image dérivée enregistrée dans la galerie : ${derivedName}` });
                messages.info('Vue enregistrée comme image dérivée');
            } else if (action === 'qr') {
                const result = await runImagePlugin('qr_code_detector', derived);
                const payload = (result?.qr_codes?.[0]?.data ?? '').toString().trim();
                if (payload) {
                    await patchImage(derived.id, { qr_payload: payload });
                    setActionResult({ title: `QR décodé (enregistré sur ${derivedName})`, text: payload });
                } else {
                    setActionResult({ title: `Aucun QR code détecté sur cette vue (dérivée ${derivedName} gardée dans la galerie).` });
                }
            } else {
                const result = await runImagePlugin('easyocr_ocr', derived);
                const items = Array.isArray(result?.results) ? result.results : [];
                const text = items.map((item: any) => (item?.text_output ?? '').toString().trim()).filter(Boolean).join('\n');
                if (text) {
                    await patchImage(derived.id, { ocr_text: text, ocr_language: 'auto' });
                    setActionResult({ title: `Texte lu (enregistré sur ${derivedName})`, text });
                } else {
                    setActionResult({ title: `Aucun texte lu sur cette vue (dérivée ${derivedName} gardée dans la galerie).` });
                }
            }
            notifyGallery();
        } catch (e) {
            messages.error(`Atelier stégano : ${String(e instanceof Error ? e.message : e)}`);
        } finally {
            setBusy(null);
        }
    };

    // ------------------------------------------------------------------
    // Rendu
    // ------------------------------------------------------------------

    if (error) {
        return <div className='geoapp-steg-workshop-error'><span className='codicon codicon-error' /> {error}</div>;
    }
    if (!info || !view) {
        return <div className='geoapp-steg-workshop-empty'><span className='codicon codicon-loading codicon-modifier-spin' /> Ouverture de l'image…</div>;
    }

    const isPlane = view.params.t === 'bitplane';
    const imageStyle: React.CSSProperties = zoom === null
        ? { maxWidth: '100%', maxHeight: '100%' }
        : { width: info.width * zoom, height: info.height * zoom, maxWidth: 'none', maxHeight: 'none' };
    if ((zoom ?? 0) > 1 || isPlane) {
        imageStyle.imageRendering = 'pixelated';
    }
    if (invertDisplay) {
        imageStyle.filter = 'invert(1)';
    }

    return (
        <div className='geoapp-steg-workshop'>
            <div className='geoapp-steg-workshop-main'>
                <div className='geoapp-steg-workshop-header'>
                    <button className='theia-button secondary' type='button' onClick={() => goTo(-1)} title='Vue précédente (←)'>
                        <span className='codicon codicon-chevron-left' />
                    </button>
                    <div className='geoapp-steg-workshop-view-label'>
                        {view.label}
                        <span className='geoapp-steg-workshop-view-count'>{viewIndex + 1} / {views.length}</span>
                    </div>
                    <button className='theia-button secondary' type='button' onClick={() => goTo(1)} title='Vue suivante (→)'>
                        <span className='codicon codicon-chevron-right' />
                    </button>
                </div>

                {info.warnings.map(warning => (
                    <div key={warning} className='geoapp-steg-workshop-warning'>
                        <span className='codicon codicon-warning' /> {warning}
                    </div>
                ))}

                <div
                    ref={stageRef}
                    className={`geoapp-steg-workshop-stage${zoom === null ? ' is-fit' : ''}`}
                    onMouseDown={onMouseDown}
                    onMouseMove={onMouseMove}
                    onMouseUp={onMouseUp}
                    onMouseLeave={() => { dragRef.current = null; }}
                >
                    <img
                        ref={imgRef}
                        src={imageUrl}
                        alt={view.label}
                        draggable={false}
                        style={imageStyle}
                        className={imageLoading ? 'is-loading' : ''}
                        onLoad={() => setImageLoading(false)}
                        onError={() => { setImageLoading(false); setImageError('Cette vue n\'a pas pu être calculée.'); }}
                    />
                    {imageError ? <div className='geoapp-steg-workshop-image-error'>{imageError}</div> : undefined}
                </div>

                <div className='geoapp-steg-workshop-toolbar'>
                    <button className='theia-button secondary' type='button' onClick={() => setZoom(null)} title='Ajuster à la fenêtre (0)'>Ajuster</button>
                    <button className='theia-button secondary' type='button' onClick={() => setZoom(1)} title='Taille réelle (1)'>100 %</button>
                    <span className='geoapp-steg-workshop-zoom'>{zoom === null ? 'ajusté' : `${Math.round(zoom * 100)} %`}</span>
                    <label className='geoapp-steg-workshop-toggle' title="Inverse noir et blanc à l'écran seulement (I)">
                        <input type='checkbox' checked={invertDisplay} onChange={e => setInvertDisplay(e.target.checked)} /> Inverser l'affichage
                    </label>
                    {info.frame_count > 1 ? (
                        <label className='geoapp-steg-workshop-frame'>
                            Frame
                            <select value={frame} onChange={e => setFrame(Number(e.target.value))}>
                                {Array.from({ length: info.frame_count }, (_, i) => <option key={i} value={i}>{i + 1} / {info.frame_count}</option>)}
                            </select>
                        </label>
                    ) : undefined}
                    <span className='geoapp-steg-workshop-spacer' />
                    <button className='theia-button secondary' type='button' disabled={Boolean(busy)} onClick={() => { void runAction('derive'); }}
                        title='Enregistrer cette vue comme image dérivée dans la galerie'>
                        <span className={busy === 'derive' ? 'codicon codicon-loading codicon-modifier-spin' : 'codicon codicon-save'} /> Dérivée
                    </button>
                    <button className='theia-button secondary' type='button' disabled={Boolean(busy)} onClick={() => { void runAction('qr'); }}
                        title='Chercher un QR code dans cette vue'>
                        <span className={busy === 'qr' ? 'codicon codicon-loading codicon-modifier-spin' : 'codicon codicon-key'} /> QR
                    </button>
                    <button className='theia-button secondary' type='button' disabled={Boolean(busy)} onClick={() => { void runAction('ocr'); }}
                        title='Lire le texte de cette vue (EasyOCR)'>
                        <span className={busy === 'ocr' ? 'codicon codicon-loading codicon-modifier-spin' : 'codicon codicon-whole-word'} /> OCR
                    </button>
                </div>
            </div>

            <aside className='geoapp-steg-workshop-side'>
                <section>
                    <h4>Image</h4>
                    <div className='geoapp-steg-workshop-facts'>
                        {[info.format, `${info.width} × ${info.height}`, info.mode, info.bit_depth ? `${info.bit_depth} bits par canal` : null]
                            .filter(Boolean).join(' · ')}
                    </div>
                </section>

                <section>
                    <h4>Plans de bits</h4>
                    <div className='geoapp-steg-workshop-planes'>
                        {info.channels.map(channel => (
                            <div key={channel.id} className='geoapp-steg-workshop-plane-row'>
                                <button
                                    type='button'
                                    className={`geoapp-steg-workshop-channel${view.params.t === 'channel' && view.params.c === channel.id ? ' is-active' : ''}`}
                                    title={`Canal ${channel.label} complet`}
                                    onClick={() => jumpToView({ t: 'channel', c: channel.id })}
                                >
                                    {channel.id}
                                </button>
                                {Array.from({ length: channel.bits }, (_, i) => channel.bits - 1 - i).map(bit => (
                                    <button
                                        key={bit}
                                        type='button'
                                        className={`geoapp-steg-workshop-plane${isPlane && view.params.c === channel.id && view.params.bit === bit ? ' is-active' : ''}`}
                                        title={`Plan ${channel.label} ${bit}`}
                                        onClick={() => jumpToView({ t: 'bitplane', c: channel.id, bit })}
                                    >
                                        {bit}
                                    </button>
                                ))}
                            </div>
                        ))}
                    </div>
                    <div className='geoapp-steg-workshop-shortcuts'>
                        <button type='button' className='theia-button secondary' onClick={() => jumpToView({ t: 'original' })}>Original</button>
                        <button type='button' className='theia-button secondary' onClick={() => jumpToView({ t: 'inverse' })}>Inversée</button>
                        {info.channels.some(c => c.id === 'A') ? (
                            <button type='button' className='theia-button secondary' onClick={() => jumpToView({ t: 'alpha_reveal' })}
                                title='Couleurs des pixels, transparence ignorée'>
                                Transparence révélée
                            </button>
                        ) : undefined}
                    </div>
                </section>

                <section>
                    <h4>Pixel</h4>
                    {pixel ? (
                        <div className='geoapp-steg-workshop-pixel'>
                            <div>
                                <span className='geoapp-steg-workshop-swatch' style={{ background: pixel.hex }} />
                                x {pixel.x}, y {pixel.y} · {pixel.hex}{pixel.alpha < 255 ? ` · alpha ${pixel.alpha}` : ''}
                            </div>
                            <table>
                                <tbody>
                                    {pixel.values.map(v => (
                                        <tr key={v.channel}>
                                            <th title={v.label}>{v.channel}</th>
                                            <td>{v.value}</td>
                                            <td className='geoapp-steg-workshop-binary'>{v.binary}</td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    ) : (
                        <div className='geoapp-steg-workshop-hint'>Cliquez sur l'image pour lire les valeurs d'un pixel.</div>
                    )}
                </section>

                {actionResult ? (
                    <section>
                        <h4>Résultat</h4>
                        <div className='geoapp-steg-workshop-result-title'>{actionResult.title}</div>
                        {actionResult.text ? <pre className='geoapp-steg-workshop-result'>{actionResult.text}</pre> : undefined}
                    </section>
                ) : undefined}

                <section className='geoapp-steg-workshop-hint'>
                    ← → : vue précédente / suivante · molette : zoom · glisser : déplacer · 0 : ajuster · 1 : 100 % · I : inverser
                </section>
            </aside>
        </div>
    );
};
