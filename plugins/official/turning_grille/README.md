# Grille tournante et grille de Cardan (`turning_grille`)

## Grille tournante (Fleissner)

Un carré de n × n cases percé de n²/4 trous. Le clair est écrit dans les trous,
ligne par ligne ; la grille tourne d'un quart de tour (sens horaire ou
antihoraire) et on continue ; après les quatre positions, chaque case a reçu
une lettre et le chiffré se relève ligne par ligne. Un texte trop court est
complété par des X ; un texte plus long remplit plusieurs grilles. Côté impair :
la case centrale reçoit une lettre si elle est percée (au premier passage),
sinon un X.

La grille s'écrit ligne par ligne (`X`, `#`, `1` ou `*` = trou ; `.`, `0`, `-`
ou `O` = plein ; lignes séparées par un retour ou `/`), ou en abrégé pour un
côté pair : un chiffre de 1 à 4 par case du quart haut gauche, qui dit dans
quel quart se trouve le trou de cette case et de ses trois images (1 haut
gauche, 2 haut droit, 3 bas droit, 4 bas gauche). Une grille qui découvre deux
fois la même case, ou jamais une case, est refusée.

Les lettres, les chiffres et `&` occupent une case ; espaces et ponctuation
sont ignorés.

**Cassage** (côté pair, longueur multiple de 16, 36, 64…) : toutes les grilles
en 4 × 4, montée avec redémarrages au-delà ; les deux sens de rotation sont
essayés si le sens est « auto ». Les deux chiffrés de l'article « Grille
(cryptography) » de Wikipédia (8 × 8, sens horaire et antihoraire, grille
inconnue) sont cassés en une douzaine de secondes.

## Grille de Cardan

Un cache fixe posé sur un texte écrit en lignes : on relève les caractères sous
les trous, ligne par ligne (le cache s'écrit comme une grille tournante).

## Sources

- dCode, « Grille tournante » : exemple 4 × 4 (FLEISSNERGRILLE -> SLLRGEFLRISEINEG).
- Wikipédia (en), « Grille (cryptography) » : chiffrés 8 × 8 dans les deux sens.
