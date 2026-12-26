/**
 * Résolution des URLs d'images des notes vers l'origine du backend.
 *
 * Le Markdown des notes contient des chemins relatifs (`/api/geocache-images/…`)
 * — portables et lisibles — mais le frontend et le backend ne partagent pas
 * la même origine : le `<img src>` doit être préfixé de la base URL du backend.
 *
 * Le renderer Markdown est une fonction pure sans accès à l'injection : ce
 * registre module-level est alimenté une fois au démarrage par
 * `NoteImageUrlContribution`. Non enregistré (tests), l'URL passe telle quelle.
 */

let resolver: ((url: string) => string) | undefined;

export function registerNoteImageUrlResolver(fn: (url: string) => string): void {
    resolver = fn;
}

export function resolveNoteImageUrl(url: string): string {
    return resolver ? resolver(url) : url;
}
