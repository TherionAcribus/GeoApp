import { Emitter } from '@theia/core/lib/common/event';

export interface Activity {
    id: string;
    title: string;
    context?: string;
    status: 'running' | 'success' | 'warning' | 'error' | 'cancelled';
    /** 0..100 ; absent = progression indéterminée. */
    progress?: number;
    detail?: string;
    started: number;
    ended?: number;
    cancel?: () => void;
    cancelling?: boolean;
}

export interface ActivityHandle {
    report: (progress?: number, detail?: string) => void;
    finish: (status: Exclude<Activity['status'], 'running'>, detail?: string) => void;
}

const MAX_FINISHED = 30;

function clampPercent(value: number | undefined): number | undefined {
    if (value === undefined || !Number.isFinite(value)) {
        return undefined;
    }
    return Math.max(0, Math.min(100, value));
}

/**
 * Registre des tâches métier en cours/terminées (imports, lots, analyses).
 * Singleton sans DI : plusieurs widgets sont construits à la main, un service
 * injectable ne les atteindrait pas. Pas de détail sensible dans les entrées :
 * ni contenu de fichier, ni token, ni prompt, ni nom d'utilisateur, ni pile
 * réseau ou exception brute.
 */
export class ActivityStore {
    private readonly emitter = new Emitter<void>();
    readonly onChange = this.emitter.event;

    private list: Activity[] = [];
    private nextId = 1;

    get entries(): readonly Activity[] {
        // Actives d'abord (plus récentes en tête), puis terminées récentes.
        return [...this.list.filter(a => a.status === 'running'), ...this.list.filter(a => a.status !== 'running')];
    }

    start(title: string, context?: string, cancel?: () => void): ActivityHandle {
        const id = `task-${this.nextId++}`;
        const entry: Activity = { id, title, context, status: 'running', started: Date.now(), cancel };
        this.list = [entry, ...this.list];
        this.emitter.fire();

        const update = (patch: Partial<Activity>): void => {
            const index = this.list.findIndex(a => a.id === id);
            if (index < 0 || this.list[index].status !== 'running') {
                return;
            }
            const next = { ...this.list[index], ...patch };
            const rest = [...this.list.slice(0, index), ...this.list.slice(index + 1)];
            if (next.status !== 'running') {
                // Terminée : en tête pour que « la plus récente » sorte d'abord,
                // puis éviction AVANT notification (les écouteurs ne voient jamais > 30).
                this.list = [next, ...rest];
                this.evictFinished();
            } else {
                this.list = [
                    ...rest.slice(0, index),
                    next,
                    ...rest.slice(index),
                ];
            }
            this.emitter.fire();
        };

        return {
            report: (progress?: number, detail?: string) => update({ progress: clampPercent(progress), detail }),
            finish: (status, detail?: string) => {
                const current = this.list.find(a => a.id === id);
                update({ status, detail, ended: Date.now(), progress: status === 'success' ? 100 : current?.progress, cancel: undefined, cancelling: false });
            },
        };
    }

    /** Demande d'annulation : marque et appelle le vrai abort, une seule fois. */
    requestCancel(id: string): void {
        const entry = this.list.find(a => a.id === id);
        if (!entry || entry.status !== 'running' || entry.cancelling || !entry.cancel) {
            return;
        }
        const index = this.list.indexOf(entry);
        this.list = [
            ...this.list.slice(0, index),
            { ...entry, cancelling: true },
            ...this.list.slice(index + 1),
        ];
        this.emitter.fire();
        try {
            entry.cancel();
        } catch {
            // L'abort lui-même a échoué : la tâche reste marquée cancelling,
            // la réponse du backend décidera du statut final.
        }
    }

    clearFinished(): void {
        const next = this.list.filter(a => a.status === 'running');
        if (next.length !== this.list.length) {
            this.list = next;
            this.emitter.fire();
        }
    }

    /** Garde toutes les tâches en cours + les 30 dernières terminées. */
    private evictFinished(): void {
        const running = this.list.filter(a => a.status === 'running');
        const finished = this.list.filter(a => a.status !== 'running').slice(0, MAX_FINISHED);
        this.list = [...running, ...finished];
    }
}

export const activities = new ActivityStore();
