# Nicodemus (`nicodemus_cipher`)

Le clair est écrit en lignes sous le mot-clé, les colonnes sont remises dans
l'ordre alphabétique, chacune est chiffrée en Vigenère par sa lettre de clé,
puis le chiffré est relevé par blocs de 5 lignes, colonne après colonne.

**Cassage** : mots du dictionnaire comme clé ; puis, pour chaque largeur, le
décalage de chaque colonne est estimé par les fréquences des lettres (il ne
dépend pas de l'ordre des colonnes), l'ordre est cherché (toutes les
permutations jusqu'à 7 colonnes) et les décalages sont affinés. Le mot-clé est
retrouvé même s'il n'est pas un mot (« QWERTZ »). Si ordre et décalages ne
forment pas un mot-clé cohérent, le résultat le signale.

Source : fiches des types de chiffres de l'American Cryptogram Association (cryptogram.org, « Cipher types ») ; les exemples de la fiche servent de tests.
