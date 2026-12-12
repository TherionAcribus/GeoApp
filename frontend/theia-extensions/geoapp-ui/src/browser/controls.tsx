/********************************************************************************
 * Contrôles de base GeoApp : bouton, bouton icône, champ de recherche, badge,
 * barre d'outils. Stylés par geoapp-ui/src/browser/style/ui.css.
 ********************************************************************************/

import * as React from 'react';

type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'secondary' | 'ghost' };

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
    ({ variant = 'primary', type = 'button', className = '', ...props }, ref) =>
        <button {...props} type={type} ref={ref} className={`geo-ui-button geo-ui-button--${variant} ${className}`.trim()} />
);
Button.displayName = 'Button';

export function IconButton({ icon, label, ...props }: Omit<ButtonProps, 'children'> & { icon: string; label: string }): React.JSX.Element {
    return <Button variant='ghost' title={label} {...props} aria-label={label}>
        <span aria-hidden='true' className={`codicon ${icon}`} />
    </Button>;
}

export const SearchInput = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement> & { label: string }>(
    ({ label, className = '', ...props }, ref) =>
        <input type='text' {...props} ref={ref} aria-label={label} className={`geo-ui-field ${className}`.trim()} />
);
SearchInput.displayName = 'SearchInput';

export function Badge({ children }: React.PropsWithChildren): React.JSX.Element {
    return <span className='geo-ui-badge'>{children}</span>;
}

export function Toolbar({ label, children }: React.PropsWithChildren<{ label: string }>): React.JSX.Element {
    return <div role='group' aria-label={label} className='geo-ui-toolbar'>{children}</div>;
}
