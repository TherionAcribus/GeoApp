# Plugin Pollux (`pollux_cipher`)

Chiffre de l'ACA (American Cryptogram Association) : le message est écrit en
Morse à séparateurs (`x` entre deux lettres, `xx` entre deux mots), puis chaque
symbole est remplacé par l'un des chiffres qui lui sont attribués.

Clé de la fiche ACA, sous les chiffres 1 2 3 4 5 6 7 8 9 0 :

```
1 2 3 4 5 6 7 8 9 0
x - . . x . - - x .
```

« Luck helps. » → `08639 34257 02417 68596 30414 56234 90874 5360`.

## Clé

- 10 symboles sous `1234567890` : `x-..x.--x.` (point, trait, `x`) ;
- ou par groupes : `.=3460 -=278 x=159` ;
- `?` (ou un chiffre absent des groupes) : chiffre inconnu.

## Décodage

- **Clé complète** : lecture directe ; les codes Morse invalides sont
  signalés (`?` dans le texte, compte dans les métadonnées).
- **Clé partielle ou absente** : toutes les répartitions des chiffres inconnus
  entre point, trait et séparateur sont essayées (3^10 = 59 049 au plus,
  moins d'une seconde). On choisit d'abord les séparateurs (pas de `xxx`, pas
  plus de 5 symboles entre deux `x`), puis les points et traits ; seules les
  répartitions qui ne donnent que des lettres et des chiffres Morse valides
  sont gardées. Elles sont classées par les quadrigrammes, avec une prime pour
  les vrais mots (le Morse donne les séparations entre mots) et une pénalité
  pour les lettres isolées qui ne sont pas des mots (« D », « T »…). Les
  10 meilleures sont proposées.

Un message très court reste ambigu : la clé partielle aide alors beaucoup.

## Encodage

La clé doit donner au moins un chiffre au point, au trait et au séparateur.
Les chiffres d'un même symbole sont utilisés à tour de rôle (l'ACA laisse le
choix libre : un même message a beaucoup de chiffrements possibles).

## Tests

Exemples de la fiche POLLUX de l'ACA et du guide de CryptoCrack.
