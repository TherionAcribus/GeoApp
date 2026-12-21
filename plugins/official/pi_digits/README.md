# Plugin Pi Digits — décimales de π, e, φ, √2 et √3

## Description

Lit les décimales d'une constante :

- **Position → chiffre** (mode `decode`) : `49 100 1000` → le chiffre à
  chaque position. La position 1 est le premier chiffre après la virgule
  (π = 3,14159… : position 1 = 1, position 2 = 4).
- **Suite → position** (mode `search`) : `999999` → `762`, la position où
  la suite commence (le « point de Feynman » de π).

Constantes : π, e, φ (nombre d'or), √2, √3, ou toutes à la fois (une
proposition par constante). Les décimales sont calculées à la demande
jusqu'à la **100 000e** (`constant_digits.py`) : environ 1 s pour π la
première fois, puis instantané (cache du processus).

## Entrées

- **text** : positions (séparées par des espaces, virgules, retours à la
  ligne) ou, en recherche, suites de chiffres.
- **mode** : `decode` (défaut) ou `search`.
- **constant** : `pi` (défaut), `e`, `phi`, `sqrt2`, `sqrt3` ou `all`.
- **count** : chiffres lus à partir de chaque position (1 à 50, défaut 1).
  `1` avec `count = 10` et `e` → `7182818284`.
- **format** :
  - `digits_only` (défaut) : chiffres concaténés, ou la coordonnée
    reconstruite ; en recherche, la première position de chaque suite ;
  - `positions_and_digits` : `position=chiffre` ;
  - `detailed` : une ligne par position ; en recherche, jusqu'à 10 positions
    par suite.
- **allowed_chars** : caractères ignorés à la lecture (défaut
  ` \t\r\n.°NSEW`), pour coller un texte de coordonnées.

## Exemples (π)

| Entrée | Format | Sortie |
|---|---|---|
| `49 100 1000` | digits_only | `199` |
| `1 2 3 4 5` | positions_and_digits | `1=1 2=4 3=1 4=5 5=9` |
| `49 100` | detailed | `Position 49: 1` / `Position 100: 9` |
| `N 48° 51.400` | digits_only | `554` (positions 48, 51, 400) |
| `999999` (search) | digits_only | `762` |

### Coordonnée par axes

Une ligne par axe reconstruit une coordonnée DDM :

```
N 19,44,25,64,41,51,87
E 50,77,20,32,69,66,60,32
```

→ `N 49° 33.654' E 006° 06.740'`

## Vérification

Les décimales calculées sont comparées dans les tests aux 1 000 premières
décimales publiées (kryptografie.de pour e, φ, √2 ; l'ancien tableau du
plugin pour π), au point de Feynman (762) et à la 100 000e décimale de π
(6).

## Metasolver

Éligible avec `input_charset` = `digits`, tags `numeral`, `no_key`,
priorité 60 (π seulement, comme avant).
