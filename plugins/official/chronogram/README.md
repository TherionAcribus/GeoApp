# Plugin Chronogramme (`chronogram`)

Additionne les lettres d'un texte qui sont des chiffres romains : I = 1,
V = 5, X = 10, L = 50, C = 100, D = 500, M = 1000. Contrairement à la
lecture d'un nombre romain, **l'ordre ne compte pas** (IV vaut 6) : c'est
ainsi qu'on cachait une date dans une inscription.

Exemple classique (Londres, 1666) : « LorD haVe MerCIe Vpon Vs »
→ L + D + V + M + C + I + V + V = **1666**.

## Options

- **letters** :
  - `uppercase` : seulement les lettres écrites en majuscule (chronogramme
    classique) ;
  - `all` : toutes les lettres, quelle que soit la casse ;
  - `auto` (défaut) : les deux propositions si le texte mélange majuscules
    et minuscules, sinon toutes les lettres.
- **u_as_v**, **j_as_i**, **w_as_vv** (activés par défaut) : conventions
  latines, U = V (5), J = I (1), W = VV (10).
- **format** : `total`, `lines` (un total par ligne, séparés par des
  espaces, pour les énigmes où chaque ligne donne un nombre) ou `detailed`
  (lettres retenues et total de chaque ligne).

Les accents sont retirés avant le comptage (é compte comme e).

## Voir aussi

`roman_code` lit un nombre romain dans l'ordre (IV = 4).
