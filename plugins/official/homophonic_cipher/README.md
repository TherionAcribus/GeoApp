# Homophonique de l'ACA (`homophonic_cipher`)

Sous l'alphabet de 25 lettres (I/J confondus), quatre lignes de nombres
(01-25, 26-50, 51-75, 76-00), chacune commençant sous une lettre de la clé
(GOLF). Chaque lettre a donc 4 nombres ; à l'encodage, ils sont pris à tour de
rôle.

**Cassage** : chaque ligne est un décalage de l'alphabet. Les décalages sont
estimés par les fréquences, puis affinés sur les quadrigrammes ; les mots de 4
lettres du dictionnaire sont aussi essayés. L'exemple de la fiche (22 nombres)
est retrouvé.

Source : fiches des types de chiffres de l'American Cryptogram Association (cryptogram.org, « Cipher types ») ; les exemples de la fiche servent de tests.
