/**
 * État de couverture d'un ami sur un périmètre de caches, et état d'une
 * cellule ami × cache.
 *
 * Le point de vigilance du panneau d'analyse : « pas de trouvaille enregistrée »
 * n'est pas « n'a pas trouvé ». Sans vérification récente **de cette cache**,
 * l'absence dans `friend_find` veut seulement dire « on n'a pas vérifié » —
 * présenter une croix à la place transformerait une lacune de données en
 * affirmation fausse.
 *
 * La couverture est **par cache** (``covered_codes`` renvoyé par
 * ``/api/friends/finds/zone/<id>/scans``) : un scan de périmètre couvre
 * exactement ce périmètre, pas la zone entière — c'est ce qui rend les
 * analyses de sortie exploitables sans analyser toute la zone.
 *
 * Fonctions pures, sans dépendance à React : le widget, le panneau latéral et
 * les tests les partagent.
 */

import type { FriendZoneScanEntry } from './friends-types';

/**
 * Couverture de l'analyse d'un ami sur un périmètre :
 *
 * - `unscanned` : jamais analysé ;
 * - `partial`   : une partie seulement du périmètre est fraîchement vérifiée ;
 * - `stale`     : analysé, mais rien du périmètre n'est fraîchement vérifié
 *   (vérifications expirées, ou scan tronqué qui n'a rien écrit, ou scan
 *   portant sur un autre périmètre) ;
 * - `fresh`     : tout le périmètre est fraîchement vérifié.
 */
export type FriendScanCoverage = 'unscanned' | 'partial' | 'stale' | 'fresh';

/**
 * Couverture d'un ami **relative à un périmètre** de codes GC.
 *
 * ``scan.covered_codes`` ne contient que les caches encore fraîches : le
 * calcul est une simple intersection, la péremption est déjà tranchée côté
 * serveur.
 */
export function scanCoverage(
    scan: FriendZoneScanEntry | undefined,
    scopeCodes: readonly string[],
): FriendScanCoverage {
    if (!scan || !scan.scanned) {
        return 'unscanned';
    }
    if (scopeCodes.length === 0) {
        // Rien à vérifier : la couverture est vacuement complète.
        return 'fresh';
    }
    const covered = new Set(scan.covered_codes ?? []);
    let coveredCount = 0;
    for (const code of scopeCodes) {
        if (covered.has(code)) {
            coveredCount += 1;
        }
    }
    if (coveredCount >= scopeCodes.length) {
        return 'fresh';
    }
    if (coveredCount > 0) {
        return 'partial';
    }
    return 'stale';
}

/**
 * Les codes du périmètre fraîchement vérifiés pour cet ami — le sous-ensemble
 * sur lequel une absence de trouvaille est un vrai négatif.
 */
export function coveredSet(scan: FriendZoneScanEntry | undefined): Set<string> {
    return new Set(scan?.covered_codes ?? []);
}

/**
 * L'absence de trouvaille n'est une information fiable que sur une couverture
 * complète et à jour. Sur toute autre couverture, elle reste une inconnue.
 */
export function coverageReliable(coverage: FriendScanCoverage): boolean {
    return coverage === 'fresh';
}

/**
 * État d'une cellule ami × cache de la matrice :
 *
 * - `found`     : trouvaille connue (preuve dans `friend_find`) ;
 * - `not_found` : pas de trouvaille **et** cache fraîchement vérifiée ;
 * - `unknown`   : pas de trouvaille, vérification absente ou périmée — à vérifier.
 */
export type FriendFindCell = 'found' | 'not_found' | 'unknown';

export function friendFindCell(found: boolean, covered: boolean): FriendFindCell {
    if (found) {
        return 'found';
    }
    return covered ? 'not_found' : 'unknown';
}

/** Libellé court du statut d'analyse, pour les listes d'amis. */
export function coverageLabel(coverage: FriendScanCoverage): string {
    switch (coverage) {
        case 'unscanned': return 'non vérifié';
        case 'partial': return 'partielle';
        case 'stale': return 'obsolète';
        default: return 'à jour';
    }
}
