# Plugin Quagmire (`quagmire_cipher`)

Les quatre Quagmire de l'ACA sont des chiffres périodiques (famille Vigenère)
dont les alphabets sont tirés d'un mot-clé (le mot sans ses lettres répétées,
puis le reste de l'alphabet) :

| Type | Alphabet clair | Alphabet chiffré |
|---|---|---|
| I | à mot-clé | normal |
| II | normal | à mot-clé |
| III | à mot-clé | le même |
| IV | à mot-clé | à un second mot-clé |

L'**indicateur** (un mot) donne la période et le réglage de chaque alphabet
chiffré : sa i-ème lettre est écrite sous la **lettre de référence** de
l'alphabet clair (A d'habitude). Exemple de la fiche Quagmire I : mot-clé
SPRINGFEVER, indicateur FLOWER sous A ; la ligne 1 est
`WXYZABCDEFGHIJKLMNOPQRSTUV` sous `SPRINGFEVABCDHJKLMOQTUWXYZ`.

Seules les lettres font avancer l'indicateur ; espaces et ponctuation sont
gardés.

## Cassage

| Connu | Cherché | Méthode |
|---|---|---|
| mot(s)-clé(s) | indicateur | chiffre périodique à tables (`periodic_cracker` : fréquences, dictionnaire d'indicateurs, recherche itérée) |
| indicateur | mot-clé | chaque mot courant (37 000 en fr + en) essayé comme mot-clé ; Quagmire IV : l'autre mot-clé doit être connu |
| mots-clés + indicateur | lettre de référence | les 26 lettres (`reference` = `auto`) |
| rien | — | seuls les **mots à essayer** (thème de la cache) servent de mot-clé, indicateur cherché |

- L'indicateur cherché fait au plus 10 lettres (option) : sur un texte court,
  un indicateur long « explique » n'importe quoi.
- L'ACA conseille 15 à 30 lignes par lettre d'indicateur : sur un texte bien
  plus court (l'exemple Quagmire IV de la fiche : 32 lettres pour une période
  de 5), le cassage échoue ; les clés données suffisent alors.
- Un mot-clé absent du dictionnaire (SPRINGFEVER, PAULBRANDT) n'est trouvé
  que s'il est proposé dans « mots à essayer ».

## Tests

Les 4 exemples des fiches QUAGMIRE de l'ACA et les 4 du guide de CryptoCrack,
dans les deux sens, plus les modes de cassage.
