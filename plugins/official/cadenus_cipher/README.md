# Cadenus (`cadenus_cipher`)

Le message compte 25 × L lettres (L = longueur du mot-clé). Écrit en 25 lignes
sous le mot-clé, il voit ses colonnes remises dans l'ordre alphabétique, et
chacune tournée : elle commence à la ligne qui porte sa lettre de clé dans
l'alphabet du côté (A Z Y X V/W U … C B). Le chiffré se relève par lignes.

**Cassage** : tous les ordres de colonnes, avec les rotations relatives
choisies par programmation dynamique sur les bigrammes entre colonnes voisines
(passage d'une ligne à la suivante compris). Le clair n'est défini qu'à une
rotation circulaire près : seules sont gardées les rotations qui redonnent un
mot-clé cohérent, et un mot-clé du dictionnaire l'emporte à égalité.

Source : fiches des types de chiffres de l'American Cryptogram Association (cryptogram.org, « Cipher types ») ; les exemples de la fiche servent de tests.
