# Monome-Dinome (`monome_dinome`)

Grille de 3 × 8 à mot-clé (I/J confondus, et une autre paire, Y/Z par défaut).
Les deux premiers des dix chiffres repèrent les lignes 2 et 3, les huit autres
les colonnes. Une lettre de la 1re ligne s'écrit avec un chiffre, les autres
avec deux. Les chiffres se donnent tels quels (6318927054) ou par un mot de 10
lettres (RMASTERTON).

**Cassage** : un chiffre de ligne n'est jamais suivi d'un autre chiffre de
ligne ni en fin de texte, ce qui écarte la plupart des 45 paires ; les paires
restantes sont classées par l'indice de coïncidence de leur découpage (un
mauvais découpage a moins de symboles, donc un indice trop haut), puis le texte
découpé est cassé comme une substitution simple. Il faut une centaine de
lettres ; une lettre rare peut rester fausse.

Source : fiches des types de chiffres de l'American Cryptogram Association (cryptogram.org, « Cipher types ») ; les exemples de la fiche servent de tests.
