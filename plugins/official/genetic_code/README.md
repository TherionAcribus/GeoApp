# Plugin Code génétique (`genetic_code`)

Décode des suites de bases d'ADN (A, C, G, T) ou d'ARN (A, C, G, U).

## Lectures

| Lecture | Exemple | Résultat |
|---|---|---|
| `codons` : code génétique standard, un codon = un acide aminé (code d'une lettre) | `CCG GAG AUA UCG` | `PEIS` |
| `three_letter` : abréviations à trois lettres | `Met-His-Gly` ou `MetHisGly` | `MHG` |
| `pseudo_dna` : pseudo-code ADN des énigmes | `AAC CTT GAT GTC` | `Beis` |

En mode `auto` (défaut), toutes les lectures possibles sont proposées et
classées par le score de langue. Les codons et le pseudo-ADN ne sont essayés
que si le texte est fait presque uniquement de bases (au moins 6).

### Codons

- Les 3 codons stop (UAA, UAG, UGA) donnent `*`, une espace ou un point
  (option **stop**). Avec **extended**, UGA = U (sélénocystéine) et UAG = O
  (pyrrolysine).
- Sortie en code d'une lettre (`M`), de trois lettres (`Met-Gly`) ou en noms
  français (`méthionine, glycine`).
- **strand** : brin tel quel, complémentaire (A↔T, C↔G), complémentaire
  inversé, ou les trois.
- **frame** : pour un texte sans séparation, les 3 cadres de lecture
  (début à la 1re, 2e ou 3e base). Un texte découpé en triplets est lu
  tel quel.

Les lettres B, J, O, U, X et Z n'ont pas d'acide aminé standard : un message
codé en codons les évite (ou les remplace, comme « Beispielklartext » qui
devient `PEISPIELKLARTEYT` sur kryptografie.de).

### Pseudo-code ADN

64 caractères numérotés de AAA à TTT (ordre A, C, G, T) : A-Z, a-z, 0-9,
avec l'espace entre N et O (`ATG`) et le point entre s et t (`GTG`). Règle
décrite sur la page « Basentripletts » de kryptografie.de ; la table est
recalculée à partir de cette règle, et l'exemple de la page
(« Beispielklartext ») sert de test.

## Encodage

- Codons : chaque lettre donne le premier codon de son acide aminé (ADN ou
  ARN selon **alphabet**). Avec stop = espace, chaque espace devient un codon
  stop. Les caractères sans équivalent sont omis et listés dans le résumé.
- Pseudo-ADN : un triplet par caractère (accents retirés).

## Métasolveur

Éligible (`letters`, famille `dna_code`), favorisé quand le texte ressemble à
une suite de bases (condition `dna_like`).
