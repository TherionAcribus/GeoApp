# Plugin Cartes et rubans perforés (`punched_media`)

## Cartes perforées (IBM 029)

Une colonne de la carte = un caractère, perforé sur les rangées 12, 11, 0 et
1 à 9 : chiffres = une perforation ; A-I = 12 + 1..9 ; J-R = 11 + 1..9 ;
S-Z = 0 + 2..9 ; ponctuation avec la rangée 8 (`.` = 12-3-8, `,` = 0-3-8…).

Écritures acceptées :

- `12-1 0-2 11-7-8 5` ;
- notation de kryptografie.de : `A1` (A ou Y = 12), `B7` (B ou X = 11),
  `02` (0 puis 2), `5` ; `_` = colonne vide. Exemple :
  `A2 A5 A9 02 B7 A9 A5 B3 B2 B3 A1 B9 03 A5 07 03` = BEISPIELKLARTEXT ;
- une grille de 12 lignes (rangées 12, 11, 0, 1 à 9 de haut en bas,
  étiquettes `12|` facultatives), `X`/`o`/`1`/`█` = trou.

## Rubans perforés

Une ligne par caractère : `o`, `●`, `*`, `X` ou `1` = trou ; `.`, espace ou
`0` = pas de trou ; `·` (trou d'entraînement) ignoré.

- 5 trous : code Baudot ITA2 (décodé par le plugin `baudot_code`) ;
- 7 ou 8 trous : ASCII, le 8e canal (parité) ignoré.

Le canal 1 (bit de poids faible) peut être écrit à gauche ou à droite : les
deux sens sont essayés et classés par le score de langue.
