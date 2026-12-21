# Transposition par route (`route_transposition`)

Le texte est écrit dans un bloc de R lignes × C colonnes en suivant une route,
puis relevé en suivant une autre. Routes : lignes, colonnes, lignes ou colonnes
en serpentin, diagonales descendantes ou remontantes (alternées ou non),
spirales horaires ou antihoraires vers le centre ou vers l'extérieur ; chacune
part de l'un des quatre coins (les spirales vers l'extérieur y finissent). Le
bloc est toujours complet : à l'encodage, des X le complètent.

**Cassage** : toutes les tailles de bloc (le nombre de lettres doit avoir des
diviseurs) et toutes les paires de routes, départagées par le découpage en
mots. Plusieurs paires de routes donnent souvent la même lecture.

Source : fiches des types de chiffres de l'American Cryptogram Association (cryptogram.org, « Cipher types ») ; les exemples de la fiche servent de tests.
