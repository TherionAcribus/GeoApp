# Plugin Morse fractionné (`fractionated_morse`)

Chiffre de l'ACA. Le message est écrit en Morse à séparateurs (`x` entre deux
lettres, `xx` entre deux mots), complété par des `x` jusqu'à un multiple de 3,
puis lu par triplets. Les 26 triplets (tous sauf `xxx`) reçoivent, dans
l'ordre `...`, `..-`, `..x`, `.-.` … `xx-`, les lettres d'un alphabet à
mot-clé :

```
R O U N D T A B L E C F G H I J K M P Q S V W X Y Z
. . . . . . . . . - - - - - - - - - x x x x x x x x
. . . - - - x x x . . . - - - x x x . . . - - - x x
. - x . - x . - x . - x . - x . - x . - x . - x . -
```

« come at once. » → `CBIIL TMHVV FL` (fiche ACA).

## Clé

Un mot-clé (alphabet : le mot sans ses lettres répétées, puis le reste de
l'alphabet) ou directement les 26 lettres de l'alphabet.

## Cassage sans clé

1. Chaque mot courant des langues choisies (environ 37 000 en français +
   anglais) est essayé comme mot-clé, ainsi que l'alphabet normal et les
   **mots-clés en plus** que vous donnez (thème de la cache). Seuls les
   alphabets qui ne donnent que des lettres et chiffres Morse valides sont
   gardés, classés par quadrigrammes avec une prime pour les vrais mots.
2. Si la meilleure lecture n'est pas déjà faite de vrais mots (moins de 85 %
   des lettres), les meilleurs alphabets sont affinés par échanges de deux
   lettres : un mot-clé absent du dictionnaire donne souvent un alphabet
   voisin d'un mot connu (GEOCACHE ≈ CHOICE), que quelques échanges
   corrigent — en général presque entièrement.

Un alphabet complètement mélangé (sans mot-clé) n'est pas cassé.

## Tests

Exemples de la fiche FRACTIONATED MORSE de l'ACA et du guide de CryptoCrack.
