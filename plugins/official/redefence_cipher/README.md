# Redefence (`redefence_cipher`)

Rail fence dont les rangées sont relevées dans l'ordre d'une clé. La clé donne
un chiffre par rangée (« 213 » : la rangée du milieu, puis celle du haut, puis
celle du bas) ; le décalage dit où commence le zigzag (0 : en haut). « 213 0 »
équivaut à « 312 2 ». Clé 123… et décalage 0 : rail fence ordinaire.

**Cassage** : toutes les clés et tous les décalages jusqu'à 7 rangées (au-delà,
montée par échanges). Les meilleures lectures sont départagées par le découpage
en mots (sinon un texte décalé d'une lettre peut passer devant), et une clé de
plus de rangées est légèrement pénalisée : sur un texte court, elle « fabrique »
plus facilement du texte. L'ACA demande 10 à 15 fois le nombre de rangées.

Source : fiches des types de chiffres de l'American Cryptogram Association (cryptogram.org, « Cipher types ») ; les exemples de la fiche servent de tests.
