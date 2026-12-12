/********************************************************************************
 * Vues d'état partagées GeoApp (vide / chargement / erreur).
 * API identique aux anciennes copies par extension (zones, alphabets,
 * earthcoach, formula-solver) ; les styles sont en .geo-ui-state* (ui.css).
 ********************************************************************************/

import * as React from 'react';
import { Button } from './controls';

/** Préfixe d'icône déduit : 'codicon-*' → codicon, sinon Font Awesome 'fa'. */
const iconClass = (icon: string): string => `${icon.startsWith('codicon-') ? 'codicon' : 'fa'} ${icon}`;

export interface EmptyStateProps {
    /** Classe d'icône Font Awesome (ex: 'fa-inbox') ou codicon (ex: 'codicon-inbox'). */
    icon?: string;
    title: string;
    description?: string;
    /** Action optionnelle (ex: bouton « Créer »). */
    action?: React.ReactNode;
    /** Occupe toute la hauteur disponible (utile quand l'état vide est seul dans le panneau). */
    fullHeight?: boolean;
}

export function EmptyState({ icon = 'fa-inbox', title, description, action, fullHeight }: EmptyStateProps): React.JSX.Element {
    return (
        <div role='status' className={`geo-ui-state${fullHeight ? ' geo-ui-state--full' : ''}`}>
            <i className={`geo-ui-state__icon ${iconClass(icon)}`} aria-hidden='true' />
            <p className='geo-ui-state__title'>{title}</p>
            {description ? <p className='geo-ui-state__desc'>{description}</p> : undefined}
            {action ? <div className='geo-ui-state__action'>{action}</div> : undefined}
        </div>
    );
}

export interface LoadingStateProps {
    message?: string;
    fullHeight?: boolean;
    /** Rendu horizontal compact (recherche en cours, panneaux étroits). */
    compact?: boolean;
}

export function LoadingState({ message = 'Chargement…', fullHeight, compact }: LoadingStateProps): React.JSX.Element {
    if (compact) {
        return (
            <div role='status' aria-busy='true' aria-live='polite' className='geo-ui-state geo-ui-state--compact'>
                <span className='geo-ui-spinner' aria-hidden='true' />
                <span className='geo-ui-state__title'>{message}</span>
            </div>
        );
    }
    return (
        <div role='status' aria-busy='true' aria-live='polite' className={`geo-ui-state${fullHeight ? ' geo-ui-state--full' : ''}`}>
            <i className='geo-ui-state__icon fa fa-spinner fa-spin' aria-hidden='true' />
            <p className='geo-ui-state__title'>{message}</p>
        </div>
    );
}

export interface ErrorStateProps {
    title?: string;
    message?: string;
    /** Callback de relance ; affiche un bouton « Réessayer » si fourni. */
    onRetry?: () => void;
    retryLabel?: string;
    fullHeight?: boolean;
    /** Rendu horizontal compact (panneaux étroits). */
    compact?: boolean;
}

export function ErrorState({ title = 'Une erreur est survenue', message, onRetry, retryLabel = 'Réessayer', fullHeight, compact }: ErrorStateProps): React.JSX.Element {
    return (
        <div role='alert' className={`geo-ui-state geo-ui-state--error${fullHeight ? ' geo-ui-state--full' : ''}${compact ? ' geo-ui-state--compact' : ''}`}>
            <i className='geo-ui-state__icon fa fa-exclamation-triangle' aria-hidden='true' />
            <p className='geo-ui-state__title'>{title}</p>
            {message ? <p className='geo-ui-state__desc'>{message}</p> : undefined}
            {onRetry ? (
                <Button variant='secondary' className='geo-ui-state__action' onClick={onRetry}>
                    {retryLabel}
                </Button>
            ) : undefined}
        </div>
    );
}
