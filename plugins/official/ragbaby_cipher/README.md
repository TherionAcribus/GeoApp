# Ragbaby (`ragbaby_cipher`)

Alphabet à mot-clé de 24 lettres (I/J et W/X confondus), ou de 26 / 36 signes.
Les lettres de chaque mot sont numérotées à partir du numéro du mot (1re lettre
du 1er mot = 1, 1re lettre du 2e mot = 2…) ; chaque lettre est remplacée par
celle qui se trouve autant de rangs plus loin dans l'alphabet. Les espaces sont
gardés ; un mot à trait d'union ou à apostrophe compte pour un mot.

**Cassage** (24 ou 26 lettres) : chaque mot du dictionnaire comme mot-clé, puis
montée par échanges sur l'alphabet. L'alphabet n'est connu qu'à une rotation
près ; le mot-clé affiché est celui qui le redonne. Une lettre absente du texte
peut rester mal placée dans l'alphabet trouvé.

Source : fiches des types de chiffres de l'American Cryptogram Association (cryptogram.org, « Cipher types ») ; les exemples de la fiche servent de tests.
